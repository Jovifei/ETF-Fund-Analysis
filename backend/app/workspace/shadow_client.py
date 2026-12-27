"""Versioned HTTPS producer delivery; receipt identity is independent of compression."""
import json, os, ssl
from datetime import datetime
from time import monotonic
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPSHandler, HTTPRedirectHandler
from app.workspace.shadow_bundle import canonical, digest
from app.workspace.shadow_auth import signed_headers

RECEIPT_VALIDATION_VERSION = "shadow-receipt-validation-v1.1-v2.1"

UPLOAD_BUDGET_SECONDS = 60


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        raise ValueError("sync redirects prohibited")

def _unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result:
            raise ValueError("duplicate sync receipt field")
        result[key]=value
    return result

def _validate_receipt(receipt,manifest,contract):
    if not isinstance(receipt,dict) or receipt.get("bundle_id")!=digest(manifest):
        raise ValueError("sync receipt bundle mismatch")
    allowed={"bundle_id"} if contract=="shadow-display-v1" else {"bundle_id","manifest_hash","status","sequence","received_at"}
    if set(receipt)!=allowed:
        raise ValueError("invalid sync receipt fields")
    if contract=="local-display-v2":
        if receipt["manifest_hash"]!=digest(manifest):
            raise ValueError("sync receipt manifest mismatch")
        if type(receipt["sequence"]) is not int or type(manifest.get("sequence")) is not int or receipt["sequence"]<1 or receipt["sequence"]!=manifest["sequence"]:
            raise ValueError("sync receipt sequence mismatch")
        if not isinstance(receipt["status"],str) or receipt["status"] not in {"accepted","already_accepted"}:
            raise ValueError("invalid sync receipt outcome")
        try:
            time=datetime.fromisoformat(receipt["received_at"])
        except (TypeError,ValueError):
            raise ValueError("invalid sync receipt timestamp") from None
        if time.tzinfo is None or time.utcoffset() is None:
            raise ValueError("sync receipt timezone required")
    return receipt


def _prepare(url, bundle):
    parsed=urlsplit(url)
    if parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment or parsed.path!="/api/shadow/sync":
        raise ValueError("exact HTTPS sync endpoint required")
    if not isinstance(bundle,dict) or not isinstance(bundle.get("manifest"),dict):
        raise ValueError("invalid sync manifest")
    manifest=bundle["manifest"]
    contract=manifest.get("contract_version") or manifest.get("contract")
    if not isinstance(contract,str) or contract not in {"shadow-display-v1","local-display-v2"}:
        raise ValueError("unsupported sync receipt contract")
    token=os.environ.get("SHADOW_PRODUCER_TOKEN","")
    if len(token)<32:
        raise ValueError("producer credential unavailable")
    return parsed, manifest, contract, token


def _send_single(url, body, manifest, contract, token, *, opener, encoding, max_wire=None, on_first=None):
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json"}
    if encoding == "gzip":
        import gzip
        body = gzip.compress(body)
    elif encoding == "xz":
        import lzma
        body = lzma.compress(body, format=lzma.FORMAT_XZ, preset=6)
    elif encoding is not None:
        raise ValueError("unsupported sync compression")
    if max_wire is not None and len(body) > max_wire:
        raise ValueError("sync request exceeds wire limit")
    if encoding:
        headers["Content-Encoding"] = encoding
    headers.update(signed_headers(body, os.environ.get("SHADOW_SIGNING_KEY_ID", ""),
                                  os.environ.get("SHADOW_SIGNING_SECRET", "")))
    proofs = [] if on_first is not None and contract == "local-display-v2" else None
    receipt = _validate_receipt(_post(url, body, headers, opener, proofs=proofs), manifest, contract)
    if proofs:
        from app.workspace.first_receipt import recover_first
        if len(proofs) != 1:
            raise ValueError("ambiguous original receipt")
        first = recover_first(proofs[0], manifest, receipt, os.environ.get("SHADOW_SIGNING_SECRET", ""))
        on_first(_validate_receipt(first, manifest, contract))
    return receipt


def upload_bundle(url, bundle, *, opener=None, compress=True):
    _, manifest, contract, token = _prepare(url, bundle)
    return _send_single(url, canonical(bundle), manifest, contract, token, opener=opener,
                        encoding="gzip" if compress else None)


def _post(url,body,headers,opener,*,deadline=None,proofs=None):
    request=Request(url,data=body,headers=headers,method="POST")
    context = ssl.create_default_context()
    # urllib applies a timeout per operation. Never start a further chunk or
    # commit after the shared allowance is spent. Keep late final receipts.
    timeout = UPLOAD_BUDGET_SECONDS if deadline is None else deadline - monotonic()
    if timeout <= 0:
        raise TimeoutError("bundle upload budget exhausted")
    if opener is None:
        response_context = build_opener(HTTPSHandler(context=context), NoRedirect()).open(request, timeout=timeout)
    else:
        response_context = opener(request, timeout=timeout, context=context)
    with response_context as response:
        status=getattr(response,"status",None)
        if status is None and callable(getattr(response,"getcode",None)):
            status=response.getcode()
        if not isinstance(status,int) or isinstance(status,bool) or status!=200:
            raise ValueError("invalid sync HTTP status")
        data=response.read(4097)
        if proofs is not None and getattr(response, "headers", None) is not None:
            from app.workspace.first_receipt import HEADER
            proofs.extend(response.headers.get_all(HEADER, []))
    if len(data)>4096:
        raise ValueError("invalid sync receipt size")
    try:
        return json.loads(data,object_pairs_hook=_unique_object)
    except (UnicodeDecodeError,json.JSONDecodeError):
        raise ValueError("invalid sync receipt JSON") from None


def upload_bundle_auto(url,bundle,*,opener=None,chunk_size=None,on_first=None):
    """Single request when canonical bytes fit 16 MiB, otherwise chunk+atomic commit.

    The receipt is validated with the same v1/v2 rules as ``upload_bundle``; a
    retry re-sends the *same* bundle bytes with fresh nonces (never recomputes).
    """
    import gzip, hashlib
    from app.workspace.shadow_chunks import CHUNK_MAX_DECODED_BYTES, CHUNK_MAX_WIRE_BYTES, chunk_meta, commit_body, split_canonical
    parsed, manifest, contract, token = _prepare(url, bundle)
    # Only enable XZ on the local producer after the receiver is upgraded.
    # The legacy v1 endpoint and staged chunk protocol stay gzip-compatible.
    encoding = os.environ.get("SHADOW_SYNC_COMPRESSION", "gzip") if contract == "local-display-v2" else "gzip"
    if encoding not in ("gzip", "xz"):
        raise ValueError("unsupported sync compression")
    body = canonical(bundle)
    size = CHUNK_MAX_DECODED_BYTES if chunk_size is None else chunk_size
    if type(size) is not int or not 0 < size <= CHUNK_MAX_DECODED_BYTES:
        raise ValueError("invalid sync chunk size")
    if len(body) <= size:
        return _send_single(url, body, manifest, contract, token, opener=opener,
                            encoding=encoding, max_wire=CHUNK_MAX_WIRE_BYTES, on_first=on_first)
    key_id=os.environ.get("SHADOW_SIGNING_KEY_ID","");secret=os.environ.get("SHADOW_SIGNING_SECRET","")
    upload_id=hashlib.sha256(body).hexdigest()
    parts=split_canonical(body,chunk_size=size)
    base=f"{parsed.scheme}://{parsed.netloc}/api/shadow/sync"
    deadline = monotonic() + UPLOAD_BUDGET_SECONDS
    for index,part in enumerate(parts):
        wire=gzip.compress(part)
        if len(wire)>CHUNK_MAX_WIRE_BYTES:
            raise ValueError("chunk wire exceeds 16 MiB")
        sha=hashlib.sha256(part).hexdigest()
        headers={"Authorization":"Bearer "+token,"Content-Type":"application/octet-stream","Content-Encoding":"identity",
                 "X-Chunk-Upload-Id":upload_id,"X-Chunk-Index":str(index),"X-Chunk-Total":str(len(parts)),"X-Chunk-Sha256":sha}
        headers.update(signed_headers(chunk_meta(upload_id,index,len(parts),sha)+b"\n"+wire,key_id,secret,path="/api/shadow/sync/chunk"))
        staged=_post(base+"/chunk",wire,headers,opener, deadline=deadline)
        if not isinstance(staged,dict) or staged.get("status")!="staged" or staged.get("index")!=index or staged.get("upload_id")!=upload_id:
            raise ValueError("chunk staging not acknowledged")
    cbody=commit_body(upload_id,len(parts))
    headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"}
    headers.update(signed_headers(cbody,key_id,secret,path="/api/shadow/sync/commit"))
    return _validate_receipt(_post(base+"/commit",cbody,headers,opener, deadline=deadline),manifest,contract)
