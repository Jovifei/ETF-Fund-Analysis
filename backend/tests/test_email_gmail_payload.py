import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'research' / 'etf_structure_features' / 'email_render'))

import base64
from email import policy
from email.parser import BytesParser
from io import BytesIO
import pytest
from PIL import Image
from gmail_payload import prepare_gmail_payload, mime_bytes

def image_bytes():
    stream=BytesIO(); Image.new('RGB',(2,2),(30,90,150)).save(stream,format='PNG'); return stream.getvalue()

def material(n=6):
    images=[{'filename':f'etf_20261130_1430_{i}.png','data':image_bytes()} for i in range(1,n+1)]
    return {'subject':'合成策略验证','body':'synthetic only','html':'<html>'+''.join(f'<img src="cid:{x["filename"]}">' for x in images)+'</html>',
            'images':images,'recipients':['owner-a@example.invalid','owner-b@example.invalid']}

@pytest.mark.parametrize('n',[5,6,7])
def test_provider_shape_and_related_mime(n):
    args=material(n); payload=prepare_gmail_payload(**args)
    assert set(payload)=={'to','subject','body','htmlBody','attachments'}
    assert payload['htmlBody']==args['html'] and payload['body']==args['body'] and payload['to']==args['recipients']
    assert len(payload['attachments'])==n
    for source,part in zip(args['images'],payload['attachments']):
        assert set(part)=={'content','filename','mimeType','inline'}
        assert part['filename']==source['filename'] and part['inline'] is True and part['mimeType']=='image/png'
        assert base64.b64decode(part['content'],validate=True)==source['data']
    msg=BytesParser(policy=policy.default).parsebytes(mime_bytes(payload))
    assert msg.get_content_type()=='multipart/related'
    assert len([p for p in msg.walk() if p.get_content_type()=='text/plain'])==1
    assert len([p for p in msg.walk() if p.get_content_type()=='text/html'])==1
    pngs=[p for p in msg.walk() if p.get_content_type()=='image/png']
    assert len(pngs)==n
    assert {p['Content-ID'] for p in pngs}=={f'<{x["filename"]}>' for x in args['images']}
    assert all(p.get_content_disposition()=='inline' for p in pngs)
    assert all(p.get_payload(decode=True)==image_bytes() for p in pngs)

@pytest.mark.parametrize('case',['missing','extra','duplicate','empty','truncated','not-png','path','bad-header','no-images','scalar-recipients','recipient-header','subject-header','html-limit','body-limit'])
def test_bad_content_is_rejected(case):
    args=material()
    if case=='missing':args['images'].pop()
    elif case=='extra':args['images'].append({'filename':'unused.png','data':image_bytes()})
    elif case=='duplicate':args['images'].append(dict(args['images'][0]))
    elif case=='empty':args['images'][0]['data']=b''
    elif case=='truncated':args['images'][0]['data']=image_bytes()[:15]
    elif case=='not-png':args['images'][0]['data']=b'not png'
    elif case in ('path','bad-header'):
        name='../outside.png' if case=='path' else 'x\r\nBcc: bad.png'
        args['html']=args['html'].replace(args['images'][0]['filename'],name);args['images'][0]['filename']=name
    elif case=='no-images':args['images']=[];args['html']='<html>strategy</html>'
    elif case=='scalar-recipients':args['recipients']='owner-a@example.invalid'
    elif case=='recipient-header':args['recipients']=['owner-a@example.invalid\r\nBcc: other@example.invalid']
    elif case=='subject-header':args['subject']='x\r\nBcc: other@example.invalid'
    elif case=='html-limit':args['html']='x'*1000001
    elif case=='body-limit':args['body']='x'*1000001
    with pytest.raises((ValueError,TypeError)):prepare_gmail_payload(**args)

def test_mutated_wire_payload_is_rejected():
    payload=prepare_gmail_payload(**material());payload['attachments'][0]['content']='not base64'
    with pytest.raises((ValueError,TypeError)):mime_bytes(payload)

def test_repeated_html_reference_still_has_one_mime_part():
    args=material(1);args['html']+=args['html'];p=prepare_gmail_payload(**args)
    msg=BytesParser(policy=policy.default).parsebytes(mime_bytes(p))
    assert len([x for x in msg.walk() if x.get_content_type()=='image/png'])==1


def test_multiline_body_and_html_survive_mime_roundtrip():
    args=material(1);args['body']='first\nsecond\n';args['html']='\n'+args['html']+'\n'
    payload=prepare_gmail_payload(**args)
    msg=BytesParser(policy=policy.default).parsebytes(mime_bytes(payload))
    assert payload['body']==args['body'] and payload['htmlBody']==args['html']
    assert next(p for p in msg.walk() if p.get_content_type()=='text/plain').get_content().replace('\r\n','\n')==args['body']


@pytest.mark.parametrize('change',['cid','inline','type','legacy-key','recipient','too-many'])
def test_mutated_provider_arguments_are_blocked(change):
    payload=prepare_gmail_payload(**material(1))
    if change=='cid':payload['htmlBody']='<img src="cid:missing.png">'
    elif change=='inline':payload['attachments'][0]['inline']=False
    elif change=='type':payload['attachments'][0]['mimeType']='image/jpeg'
    elif change=='legacy-key':payload['html_body']=payload.pop('htmlBody')
    elif change=='recipient':payload['to']=['not-an-address']
    elif change=='too-many':payload['attachments']*=101
    with pytest.raises((ValueError,TypeError)):mime_bytes(payload)


def test_decoded_total_size_limit_is_enforced(monkeypatch):
    import gmail_payload
    monkeypatch.setattr(gmail_payload,'MAX_TOTAL_BYTES',len(image_bytes())-1)
    with pytest.raises(ValueError):prepare_gmail_payload(**material(1))


@pytest.mark.parametrize('html',['<p>cid:foo.png</p>','<!-- <img src="cid:foo.png"> -->'])
def test_plain_text_or_comment_is_not_a_cid_image(html):
    args=material(1);args['images'][0]['filename']='foo.png';args['html']=html
    with pytest.raises(ValueError):prepare_gmail_payload(**args)
