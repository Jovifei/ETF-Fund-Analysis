"""Disabled-by-default shadow synchronization; producer authority is write-only."""
import hmac
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from app.core.config import get_settings
from app.core.security import require_current_user, require_private_access
from app.workspace.shadow_bundle import ShadowStore
from app.workspace.shadow_auth import verify_request
from app.workspace.shadow_chunks import CHUNK_MAX_DECODED_BYTES, CHUNK_MAX_WIRE_BYTES
router=APIRouter(prefix='/api/shadow',tags=['shadow'])
def store():
    settings=get_settings()
    if not settings.shadow_sync_enabled:raise HTTPException(404,'shadow disabled')
    return ShadowStore(settings.shadow_sync_root,code_sha=settings.shadow_sync_code_sha,config_hash=settings.shadow_sync_config_hash,max_bytes=settings.shadow_sync_max_bytes,max_generations=settings.shadow_sync_max_generations)
def sync_domain(settings):
    from app.workspace.sync_domain import SyncDomain
    return SyncDomain(settings.shadow_sync_root,
                      roots=(getattr(settings, 'local_display_v2_store_root', settings.shadow_sync_root),),
                      max_bytes=getattr(settings, 'local_display_v2_max_bytes', 67108864))


def _verify(body, request, settings, domain, *, path='/api/shadow/sync'):
    try:
        verify_request(body,request.headers,settings.shadow_sync_root,settings.shadow_sync_active_key_id,
                       settings.shadow_sync_signing_secret.get_secret_value(),path=path,domain=domain)
    except (ValueError,OSError):
        raise HTTPException(401, 'request authentication rejected') from None


def _decode_single(raw, encoding, settings):
    limit = min(CHUNK_MAX_DECODED_BYTES, getattr(settings, "local_display_v2_max_decompressed_bytes", 67108864),
                settings.shadow_sync_max_request_bytes)
    if type(limit) is not int or limit <= 0:
        raise HTTPException(413, "invalid decompressed bundle limit")
    if encoding == "gzip":
        import gzip
        import zlib
        from io import BytesIO

        try:
            with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
                raw = stream.read(limit + 1)
        except (OSError, EOFError, zlib.error):
            raise HTTPException(400, "invalid gzip payload") from None
    elif encoding == "xz":
        import lzma

        # Bound the decoder dictionary independently of the JSON output.
        try:
            decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=12 * 1024 * 1024)
            raw = decoder.decompress(raw, max_length=limit + 1)
        except lzma.LZMAError:
            raise HTTPException(400, "invalid xz payload") from None
        if len(raw) <= limit and (not decoder.eof or decoder.unused_data):
            raise HTTPException(400, "invalid xz stream")
    elif encoding not in ("", "identity"):
        raise HTTPException(415, "unsupported bundle encoding")
    if len(raw) > limit:
        raise HTTPException(413, "decompressed bundle too large")
    return raw


@router.post('/sync')
async def sync(request: Request, response: Response):
    target=store();settings=get_settings();_producer_auth(request,settings)
    raw=await _read_bounded(request,min(CHUNK_MAX_WIRE_BYTES, settings.shadow_sync_max_request_bytes))
    domain=sync_domain(settings)
    try:
        with domain.locked():
            _verify(raw,request,settings,domain)
            encodings = request.headers.getlist("content-encoding")
            if len(encodings) > 1:
                raise HTTPException(415, "ambiguous bundle encoding")
            raw = _decode_single(raw, encodings[0].lower() if encodings else "", settings)
            value, size = _parse_verified_body(raw, settings), len(raw)
            del raw
            return _publish_value(value, size, target, settings, domain, response=response)
    except HTTPException:
        raise
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        raise HTTPException(409,'bundle rejected') from None


def _parse_verified_body(raw, settings):
    import json

    # Both transports have authenticated and bounded the incoming body. Release
    # the previous parsed copy before allocating its replacement, not on reads.
    if getattr(settings, "workspace_research_source", None) == "local_bundle":
        from app.workspace.local_display_read import release_single_entry_for_upload
        release_single_entry_for_upload(settings.local_display_v2_store_root)
    return json.loads(raw)


def _publish_decoded(raw_body,target,settings,domain=None):
    """Shared atomic publish for single-request and reassembled chunked bundles."""
    return _publish_value(_parse_verified_body(raw_body, settings), len(raw_body), target, settings, domain)


def _publish_value(value, size, target, settings, domain, *, response=None):
    if not isinstance(value, dict) or not isinstance(value.get('manifest'), dict):
        raise ValueError('invalid bundle envelope')
    manifest = value.get('manifest', {})
    contract = manifest.get('contract_version') or manifest.get('contract')
    if contract == 'local-display-v2':
        from app.workspace import display_scope
        # Approved 34-code scope is checked before any store mutation, so a
        # rejected publication leaves latest/previous and all files unchanged.
        try:
            display_scope.assert_approved_display_universe(manifest.get('universe'))
        except display_scope.ApprovedScopeSourceError:
            raise HTTPException(409,'approved_scope_unavailable') from None
        except display_scope.ApprovedScopeMismatch:
            raise HTTPException(409,'scope_mismatch') from None
        import re
        approved_sha = getattr(settings, 'shadow_sync_code_sha', '')
        approved_config = getattr(settings, 'shadow_sync_config_hash', '')
        if not re.fullmatch(r'[0-9a-f]{40}', approved_sha) or not re.fullmatch(r'[0-9a-f]{64}', approved_config):
            raise ValueError('approved runtime identity unavailable')
        from app.workspace.local_display_read import LocalDisplayStore
        max_bytes = getattr(settings, 'local_display_v2_max_bytes', 335544320)
        max_generations = getattr(settings, 'shadow_sync_max_generations', 20)
        store_v2 = LocalDisplayStore(settings.local_display_v2_store_root, max_bytes=max_bytes, domain=domain, max_generations=max_generations)
        # New activations must match the live approved identity. Older-sequence
        # re-acks (same or restored historical bundle_id) skip that gate so an
        # evicted slot can be re-acknowledged after a later cutover.
        seq = manifest.get('sequence')
        latest = None
        try:
            latest_path = store_v2.latest_link
            if latest_path.exists():
                latest = store_v2._load_pointer(latest_path, for_budget=True)
        except Exception:
            latest = None
        is_historical = (
            isinstance(seq, int) and latest is not None and isinstance(latest.get('sequence'), int)
            and seq < latest['sequence']
        )
        if not is_historical:
            if manifest.get('code_sha') != approved_sha or manifest.get('config_hash') != approved_config:
                raise ValueError('runtime identity mismatch')
        receipt = store_v2.publish(value)
        if response is not None and not is_historical:
            from app.workspace.first_receipt import HEADER, current_proof
            proof = current_proof(store_v2, manifest, receipt, settings.shadow_sync_signing_secret.get_secret_value())
            if proof is not None:
                response.headers[HEADER] = proof
        return receipt
    if domain is not None:
        # V1 retains its own exact receipt/validation contract, but shares the disk
        # domain. This conservative peak allowance covers blobs, manifest and pointers.
        domain.reserve(2 * size + 4096)
    return target.publish(value)


def _producer_auth(request,settings):
    secret=settings.shadow_sync_producer_token.get_secret_value()
    supplied=request.headers.get('Authorization','')
    if len(secret)<32 or not hmac.compare_digest(supplied.encode('utf-8'),('Bearer '+secret).encode('utf-8')):raise HTTPException(401,'producer credential required')


async def _read_bounded(request,limit):
    body=bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body)>limit:raise HTTPException(413,'request too large')
    return bytes(body)


@router.post('/sync/chunk')
async def sync_chunk(request:Request):
    from app.workspace.shadow_chunks import CHUNK_MAX_WIRE_BYTES, ChunkBusy, ChunkRejected, ChunkStaging, chunk_meta
    store();settings=get_settings();_producer_auth(request,settings)
    wire=await _read_bounded(request,CHUNK_MAX_WIRE_BYTES)
    h=request.headers
    try:
        upload_id=h.get('X-Chunk-Upload-Id','');index=int(h.get('X-Chunk-Index',''));total=int(h.get('X-Chunk-Total',''));chunk_sha=h.get('X-Chunk-Sha256','')
        signed=chunk_meta(upload_id,index,total,chunk_sha)+b'\n'+wire
    except (ValueError,UnicodeError):
        raise HTTPException(400,'invalid chunk headers') from None
    domain=sync_domain(settings)
    try:
        with domain.locked():
            _verify(signed,request,settings,domain,path='/api/shadow/sync/chunk')
            return ChunkStaging(settings.shadow_sync_root,domain=domain).put(upload_id,index,total,chunk_sha,wire)
    except ChunkBusy:
        raise HTTPException(409,'chunk staging busy') from None
    except ChunkRejected as exc:
        raise HTTPException(422,str(exc)) from None
    except (ValueError,OSError):
        raise HTTPException(409,'sync domain rejected') from None


@router.post('/sync/commit')
async def sync_commit(request:Request):
    import json
    from app.workspace.shadow_chunks import ChunkRejected, ChunkStaging
    target=store();settings=get_settings();_producer_auth(request,settings)
    body=await _read_bounded(request,512)
    domain=sync_domain(settings)
    try:
        with domain.locked():
            _verify(body,request,settings,domain,path='/api/shadow/sync/commit')
            spec=json.loads(body)
            if not isinstance(spec,dict) or set(spec)!={'upload_id','total'}:
                raise HTTPException(400,'invalid commit')
            return ChunkStaging(settings.shadow_sync_root,domain=domain).commit(
                spec['upload_id'],spec['total'],lambda raw:_publish_decoded(raw,target,settings,domain))
    except ChunkRejected as exc:
        raise HTTPException(422,str(exc)) from None
    except HTTPException:
        raise
    except (ValueError,TypeError,KeyError,OSError,RecursionError):
        raise HTTPException(409,'bundle rejected') from None


@router.get('/bundle',dependencies=[Depends(require_private_access),Depends(require_current_user)])
def bundle(response:Response,bundle_id:str|None=None):
    response.headers["Cache-Control"]="private, no-store"
    settings = get_settings()
    if getattr(settings, 'workspace_research_source', 'database') == 'local_bundle':
        from app.workspace.local_display_read import LocalDisplayStore
        store_v2 = LocalDisplayStore(settings.local_display_v2_store_root, max_bytes=getattr(settings, 'local_display_v2_max_bytes', 67108864))
        loaded = store_v2.load_bundle(generation=bundle_id)
        if not loaded:
            raise HTTPException(410, 'local display bundle unavailable or expired')
        return loaded
    try:return store().read(bundle_id=bundle_id)
    except (ValueError,KeyError,FileNotFoundError):raise HTTPException(410,'shadow bundle unavailable or expired') from None
