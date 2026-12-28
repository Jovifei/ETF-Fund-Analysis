from datetime import datetime,timedelta,timezone
import importlib.util
from pathlib import Path
import json,sqlite3,sys
import pytest
from app.workspace.shadow_bundle import digest
from test_local_digest import packet as packet
from test_local_digest import settled_packet as settled_packet
from test_local_digest import AT

@pytest.fixture
def cli():
    path=Path(__file__).resolve().parents[2]/"scripts"/"run_local_notifications.py"
    def load():
        assert path.is_file(), "notification CLI is missing"
        spec=importlib.util.spec_from_file_location("notification_cli_test",path)
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    return load


@pytest.mark.skipif(sys.platform!="win32",reason="CurrentUser DPAPI setup is native Windows only")
def test_configuration_uses_hidden_secret_prompt_and_no_network(cli,tmp_path):
    cli=cli()
    from app.workspace.local_notifications import load_smtp_config
    (tmp_path/".local-live").touch()
    answers=iter(["fixture@example.invalid","smtp.example.invalid","465","ssl",""])
    result=cli.configure(tmp_path,ask=lambda p:next(answers),secret=lambda p:"synthetic-code")
    assert result["state"]=="CONFIGURED" and result["enabled"] is False
    config,policy=load_smtp_config(tmp_path)
    assert config.password=="synthetic-code" and not policy["enabled"]
    assert "synthetic-code" not in str(result) and "fixture@" not in str(result)


def seed(root,bundle,receipt):
    (root/".local-live").touch();(root/"state").mkdir(exist_ok=True);(root/"outbox").mkdir()
    path=root/"outbox"/"bundle_7.json";path.write_text(json.dumps(bundle))
    path.with_suffix(".receipt.json").write_text(json.dumps(receipt))
    with sqlite3.connect(root/"state"/"schedule.sqlite3") as db:
        db.execute("CREATE TABLE attempts (slot_id TEXT,status TEXT,code_sha TEXT,config_hash TEXT,bundle_file TEXT,receipt TEXT,sequence INTEGER,finished_at TEXT)")
        db.execute("INSERT INTO attempts VALUES (?,?,?,?,?,?,?,?)",("2026-10-26 14:30","DELIVERED","a"*40,"b"*64,path.name,json.dumps(receipt),7,AT.isoformat()))


def test_dispatch_builds_once_and_never_sends_when_preview(cli,tmp_path,packet):
    cli=cli()
    b,r=packet;seed(tmp_path,b,r)
    result=cli.dispatch(tmp_path,now=AT+timedelta(minutes=1),code_sha="a"*40,config_hash="b"*64,
                        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    assert result["state"]=="PREVIEW" and result["queued"]==1
    result=cli.dispatch(tmp_path,now=AT+timedelta(minutes=2),code_sha="a"*40,config_hash="b"*64,
                        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    assert result["queued"]==0


def test_missing_delivery_emits_status_at_deadline(cli,tmp_path):
    cli=cli()
    (tmp_path/".local-live").touch()
    result=cli.dispatch(tmp_path,now=AT+timedelta(minutes=15),code_sha="a"*40,config_hash="b"*64,
                        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    assert result["queued"]==1 and result["notices"][0]["kind"]=="status"
    assert "body" not in str(result)


@pytest.mark.parametrize("seconds", [600, 601, 3600])
def test_ready_package_first_seen_at_cutoff_never_creates_late_strategy(cli,tmp_path,packet,monkeypatch,seconds):
    cli=cli(); b,r=packet; seed(tmp_path,b,r)
    monkeypatch.setattr(cli,"build_digest",lambda **kwargs: pytest.fail("expired slot must not build strategy"))
    args=dict(now=AT+timedelta(seconds=seconds),code_sha="a"*40,config_hash="b"*64,
        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    first=cli.dispatch(tmp_path,**args)
    assert first["queued"]==1 and [n["kind"] for n in first["notices"]]==["status"]
    assert cli.dispatch(tmp_path,**args)["queued"]==0


def test_corrupt_receipt_produces_deadline_status_and_continues_other_slots(cli,tmp_path,packet):
    cli=cli();b,r=packet;seed(tmp_path,b,r)
    (tmp_path/"outbox"/"bundle_7.receipt.json").write_text("not JSON")
    result=cli.dispatch(tmp_path,now=AT+timedelta(minutes=20),code_sha="a"*40,config_hash="b"*64,
        dry_run=True,recipient_id="c"*64,slots=("14:30","11:40"),calendar_verified=True)
    assert result["queued"]==2
    assert [x["kind"] for x in result["notices"]]==["status","status"]


@pytest.mark.parametrize("shape",["row_scalar","quote_string","detail_scalar","quote_flag_string"])
def test_semantic_bad_shapes_become_status_instead_of_stopping_dispatch(cli,tmp_path,packet,shape):
    cli=cli();b,r=packet
    from app.workspace.local_display_contract import compute_parts_hashes
    if shape=="row_scalar":b["parts"]["overview"]["rows"]=[123]
    elif shape=="quote_string":b["parts"]["details"]["510300.SH"]["quote"]="invalid"
    elif shape=="detail_scalar":b["parts"]["details"]["510300.SH"]=17
    else:b["parts"]["details"]["510300.SH"]["quote"]["is_realtime"]="false"
    b["manifest"]["parts_hashes"]=compute_parts_hashes(b["parts"])
    r.update(bundle_id=digest(b["manifest"]),manifest_hash=digest(b["manifest"]))
    seed(tmp_path,b,r)
    result=cli.dispatch(tmp_path,now=AT+timedelta(minutes=20),code_sha="a"*40,config_hash="b"*64,
        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    assert result["queued"]==1 and result["notices"][0]["kind"]=="status"


@pytest.mark.skipif(sys.platform!="win32",reason="CurrentUser DPAPI setup is native Windows only")
def test_enable_and_disable_subcommands(cli,tmp_path):
    cli=cli()
    (tmp_path/".local-live").touch()
    answers=iter(["fixture@example.invalid","smtp.example.invalid","465","ssl",""])
    result=cli.configure(tmp_path,ask=lambda p:next(answers),secret=lambda p:"code-123")
    assert result["enabled"] is False

    # enable command
    rc=cli.main(["enable","--root",str(tmp_path),"--confirm-owner-switchover"])
    assert rc==0
    from app.workspace.local_notifications import load_smtp_config
    _,policy=load_smtp_config(tmp_path)
    assert policy["enabled"] is True

    # disable command
    rc=cli.main(["disable","--root",str(tmp_path)])
    assert rc==0
    _,policy=load_smtp_config(tmp_path)
    assert policy["enabled"] is False


class _RecordingStream:
    def __init__(self,*,fail=False):
        self.reconfigure_calls=[]
        self.fail=fail
        self.written=[]
    def reconfigure(self,**kwargs):
        self.reconfigure_calls.append(kwargs)
        if self.fail:
            raise ValueError("stream does not support reconfigure")
    def write(self,text):
        self.written.append(text)
    def flush(self):
        pass


def test_stdio_is_pinned_to_utf8(cli,monkeypatch):
    cli=cli()
    out,err=_RecordingStream(),_RecordingStream()
    monkeypatch.setattr(sys,"stdout",out)
    monkeypatch.setattr(sys,"stderr",err)
    cli._force_utf8_stdio()
    assert out.reconfigure_calls==[{"encoding":"utf-8"}]
    assert err.reconfigure_calls==[{"encoding":"utf-8"}]


def test_stdio_pinning_survives_streams_without_reconfigure(cli,monkeypatch):
    cli=cli()
    out,err=_RecordingStream(fail=True),_RecordingStream(fail=True)
    monkeypatch.setattr(sys,"stdout",out)
    monkeypatch.setattr(sys,"stderr",err)
    cli._force_utf8_stdio()


def test_main_forces_utf8_stdio_before_printing(cli,tmp_path,monkeypatch):
    cli=cli()
    (tmp_path/".local-live").touch()
    out,err=_RecordingStream(),_RecordingStream()
    monkeypatch.setattr(sys,"stdout",out)
    monkeypatch.setattr(sys,"stderr",err)
    rc=cli.main(["status","--root",str(tmp_path)])
    assert rc==1
    assert out.reconfigure_calls==[{"encoding":"utf-8"}]
    assert err.reconfigure_calls==[{"encoding":"utf-8"}]
    assert "CONFIG_REQUIRED" in "".join(out.written)


def test_main_preview_only_selected_eod_slot_reads_settlement(cli,tmp_path,monkeypatch,capsys):
    from types import SimpleNamespace
    cli=cli()
    (tmp_path/".local-live").touch()
    observed=[]
    at=AT.replace(hour=10,minute=0)
    class Clock(datetime):
        @classmethod
        def now(cls,tz=None):return at.astimezone(tz) if tz else at.replace(tzinfo=None)
    class Analysis:
        analyze=None
        def __init__(self,*args,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
    def read(root,session,slot,*identity):
        observed.append((session,slot))
        return None
    monkeypatch.setattr(cli,"datetime",Clock)
    monkeypatch.setattr(cli,"read_delivery",read)
    monkeypatch.setattr("app.services.analysis_service.AnalysisService",Analysis)
    monkeypatch.setattr("app.services.trading_calendar_service.TradingCalendarService.decision",
                        lambda self,day:SimpleNamespace(verified=True,is_trade_day=True))
    assert cli.main(["preview","--root",str(tmp_path),"--code-sha","a"*40,
                     "--config-hash","b"*64,"--slots","18:00"])==0
    result=json.loads(capsys.readouterr().out)
    assert observed==[("2026-10-26","17:40")]
    assert [(x["slot"],x["kind"]) for x in result["notices"]]==[("18:00","status")]
    assert result["deliveries"]==[]


def test_expired_backlog_does_not_block_current_eod_and_restart_does_not_resend(cli,tmp_path,settled_packet,monkeypatch):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig
    cli=cli()
    at=AT.replace(hour=10,minute=0)
    bundle,receipt=settled_packet
    seed(tmp_path,bundle,receipt)
    with sqlite3.connect(tmp_path/"state"/"schedule.sqlite3") as db:
        db.execute("UPDATE attempts SET slot_id='2026-10-26 17:40',finished_at=?",(receipt["received_at"],))
    queue=NotificationQueue(tmp_path)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    recipient=config.recipient_id
    for days in range(1,5):
        queue.enqueue(subject="ETF研究状态",body="合成过期状态",now=at-timedelta(days=1),
            binding={"session":(at-timedelta(days=days)).date().isoformat(),"slot":"18:00","kind":"status","generation":None,
                     "bundle_id":None,"recipient_id":recipient})
    other=queue.enqueue(subject="ETF研究状态",body="另一个档位",now=at-timedelta(minutes=1),
        binding={"session":"2026-10-26","slot":"14:30","kind":"status","generation":None,
                 "bundle_id":None,"recipient_id":recipient})
    corrupt=queue.enqueue(subject="ETF研究状态",body="合成损坏状态",now=at-timedelta(minutes=1),
        binding={"session":"2026-10-26","slot":"18:00","kind":"late","generation":6,
                 "bundle_id":"d"*64,"recipient_id":recipient})
    with queue._transaction() as db:
        db.execute("UPDATE messages SET body='tampered' WHERE id=?",(corrupt,))
    sent=[]
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:lambda message:sent.append(message))
    args=dict(now=at,code_sha="a"*40,config_hash="b"*64,slots=("18:00",),calendar_verified=True)
    result=cli.dispatch(tmp_path,**args)
    assert len(sent)==1 and sent[0].binding["session"]=="2026-10-26"
    assert sent[0].binding["slot"]=="18:00" and sent[0].binding["kind"]=="eod"
    assert sent[0].binding["generation"]==7 and sent[0].binding["bundle_id"]==receipt["bundle_id"]
    rows=NotificationQueue(tmp_path).summary()
    assert len([r for r in rows if r["state"]=="FAILED" and r["reason"]=="notification_expired" and r["attempts"]==0])==4
    assert next(r for r in rows if r["notification_id"]==corrupt)["reason"]=="payload_integrity_failed"
    assert next(r for r in rows if r["notification_id"]==other)["state"]=="READY"
    assert len([r for r in rows if r["state"]=="ACCEPTED" and r["attempts"]==1])==1
    assert result["queued"]==1
    assert cli.dispatch(tmp_path,**args)["queued"]==0 and len(sent)==1


@pytest.mark.parametrize("outcome",["accepted","ambiguous","interrupted","rejected"])
def test_eod_status_blocks_late_package_new_batch_and_restart(cli,tmp_path,settled_packet,monkeypatch,outcome):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig,DeliveryRejected
    from app.workspace.local_digest import build_digest
    cli=cli()
    (tmp_path/".local-live").touch()
    at=AT.replace(hour=10,minute=0)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    sent=[]
    def transport(message):
        sent.append(message)
        if len(sent)==1 and outcome=="ambiguous":raise TimeoutError("synthetic unknown outcome")
        if len(sent)==1 and outcome=="interrupted":raise KeyboardInterrupt()
        if len(sent)==1 and outcome=="rejected":raise DeliveryRejected(retryable=True)
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:transport)
    args=dict(code_sha="a"*40,config_hash="b"*64,slots=("18:00",),calendar_verified=True)
    if outcome=="interrupted":
        with pytest.raises(KeyboardInterrupt):cli.dispatch(tmp_path,now=at,**args)
    else:cli.dispatch(tmp_path,now=at,**args)
    assert len(sent)==1 and sent[0].binding["kind"]=="status"
    before=NotificationQueue(tmp_path).summary()
    expected_state={"accepted":"ACCEPTED","ambiguous":"AMBIGUOUS","interrupted":"AMBIGUOUS","rejected":"FAILED"}[outcome]
    assert len(before)==1 and before[0]["state"]==expected_state
    bundle,receipt=settled_packet
    seed(tmp_path,bundle,receipt)
    for sequence in (7,8):
        bundle["manifest"]["sequence"]=sequence
        receipt.update(sequence=sequence,bundle_id=digest(bundle["manifest"]),manifest_hash=digest(bundle["manifest"]))
        path=tmp_path/"outbox"/f"bundle_{sequence}.json"
        path.write_text(json.dumps(bundle),encoding="utf-8")
        path.with_suffix(".receipt.json").write_text(json.dumps(receipt),encoding="utf-8")
        with sqlite3.connect(tmp_path/"state"/"schedule.sqlite3") as db:
            db.execute("UPDATE attempts SET slot_id='2026-10-26 17:40',bundle_file=?,sequence=?,receipt=?,finished_at=?",
                       (path.name,sequence,json.dumps(receipt),receipt["received_at"]))
        loaded=cli.read_delivery(tmp_path,"2026-10-26","17:40","a"*40,"b"*64)
        assert loaded[0]["manifest"]["sequence"]==loaded[1]["sequence"]==sequence
        assert loaded[1]["bundle_id"]==digest(loaded[0]["manifest"])==receipt["bundle_id"]
        observed_at=at+timedelta(minutes=sequence-6)
        qualified=build_digest(bundle=loaded[0],receipt=loaded[1],session="2026-10-26",slot="18:00",kind="eod",
            recipient_id=config.recipient_id,now=observed_at,expected_code_sha="a"*40,expected_config_hash="b"*64)
        assert qualified.binding["generation"]==sequence and qualified.binding["bundle_id"]==receipt["bundle_id"]
        result=cli.dispatch(tmp_path,now=observed_at,**args)
        assert result["queued"]==0 and len(sent)==(2 if outcome=="rejected" else 1)
        if outcome=="rejected":
            assert (sent[0].notification_id,sent[0].subject,sent[0].body,sent[0].binding)==(
                sent[1].notification_id,sent[1].subject,sent[1].body,sent[1].binding)
            rows=NotificationQueue(tmp_path).summary()
            assert len(rows)==1 and rows[0]["notification_id"]==before[0]["notification_id"]
            assert rows[0]["state"]=="ACCEPTED" and rows[0]["attempts"]==2
        else:
            assert NotificationQueue(tmp_path).summary()==before
    assert {p.name for p in (tmp_path/"outbox").glob("bundle_*.json") if not p.name.endswith(".receipt.json")}=={"bundle_7.json","bundle_8.json"}


@pytest.mark.parametrize("ready_before_deadline",[True,False])
def test_intraday_first_send_before_deadline_or_status_without_late_resend(cli,tmp_path,packet,monkeypatch,ready_before_deadline):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig
    from app.workspace.local_digest import build_digest
    cli=cli()
    (tmp_path/".local-live").touch()
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    sent=[]
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:sent.append)
    args=dict(code_sha="a"*40,config_hash="b"*64,slots=("14:30",),calendar_verified=True)
    assert cli.dispatch(tmp_path,now=AT.replace(minute=31),**args)["queued"]==0 and sent==[]
    if not ready_before_deadline:
        result=cli.dispatch(tmp_path,now=AT.replace(minute=40),**args)
        assert result["queued"]==1 and len(sent)==1 and sent[0].binding["kind"]=="status"
    bundle,receipt=packet
    seed(tmp_path,bundle,receipt)
    observed_at=AT.replace(minute=39 if ready_before_deadline else 41)
    qualified=build_digest(bundle=bundle,receipt=receipt,session="2026-10-26",slot="14:30",
        kind="normal" if ready_before_deadline else "late",recipient_id=config.recipient_id,now=observed_at,
        expected_code_sha="a"*40,expected_config_hash="b"*64)
    assert qualified.binding["generation"]==7 and qualified.binding["bundle_id"]==receipt["bundle_id"]
    result=cli.dispatch(tmp_path,now=observed_at,**args)
    assert result["queued"]==(1 if ready_before_deadline else 0)
    assert len(sent)==1 and sent[0].binding["kind"]==("normal" if ready_before_deadline else "status")
    assert cli.dispatch(tmp_path,now=AT.replace(minute=42),**args)["queued"]==0 and len(sent)==1
    assert len(NotificationQueue(tmp_path).summary())==1


@pytest.mark.parametrize("seconds, expected", [(599,"normal"),(600,"status"),(601,"status")])
def test_intraday_exact_slot_window(cli,tmp_path,packet,seconds,expected):
    cli=cli(); bundle,receipt=packet; seed(tmp_path,bundle,receipt)
    at=AT.replace(minute=30)+timedelta(seconds=seconds)
    result=cli.dispatch(tmp_path,now=at,code_sha="a"*40,config_hash="b"*64,
                        dry_run=True,recipient_id="c"*64,slots=("14:30",),calendar_verified=True)
    assert [item["kind"] for item in result["notices"]]==[expected]


def test_existing_legacy_late_blocks_new_slot_event_and_cannot_send(cli,tmp_path,packet,monkeypatch):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig
    cli=cli(); bundle,receipt=packet; seed(tmp_path,bundle,receipt)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    queue=NotificationQueue(tmp_path)
    identifier=queue.enqueue(subject="合成研究",body="合成内容",now=AT,
        binding={"session":"2026-10-26","slot":"14:30","kind":"late","generation":7,
                 "bundle_id":receipt["bundle_id"],"recipient_id":config.recipient_id})
    sent=[]
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:sent.append)
    args=dict(now=AT.replace(minute=41),code_sha="a"*40,config_hash="b"*64,slots=("14:30",),calendar_verified=True)
    assert cli.dispatch(tmp_path,**args)["queued"]==0
    assert cli.dispatch(tmp_path,**args)["queued"]==0 and sent==[]
    assert [row["notification_id"] for row in NotificationQueue(tmp_path).summary()]==[identifier]


def test_intraday_ambiguous_restart_and_cutoff_never_create_second_notice(cli,tmp_path,packet,monkeypatch):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig
    cli=cli(); bundle,receipt=packet; seed(tmp_path,bundle,receipt)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    sent=[]
    def uncertain(message):
        sent.append(message.notification_id)
        raise TimeoutError("synthetic unknown outcome")
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:uncertain)
    args=dict(code_sha="a"*40,config_hash="b"*64,slots=("14:30",),calendar_verified=True)
    assert cli.dispatch(tmp_path,now=AT.replace(minute=35),**args)["queued"]==1
    before=NotificationQueue(tmp_path).summary()
    assert len(sent)==1 and len(before)==1 and before[0]["state"]=="AMBIGUOUS"
    assert cli.dispatch(tmp_path,now=AT.replace(minute=41),**args)["queued"]==0
    assert len(sent)==1 and NotificationQueue(tmp_path).summary()==before


def test_dispatch_rechecks_clock_after_build_before_first_intraday_send(cli,tmp_path,packet,monkeypatch):
    from app.workspace.local_notifications import SMTPConfig
    cli=cli(); bundle,receipt=packet; seed(tmp_path,bundle,receipt)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    sent=[]; clock_value=[AT.replace(minute=39)]
    real_build=cli.build_digest
    def build_then_cross(**kwargs):
        result=real_build(**kwargs)
        clock_value[0]=AT.replace(minute=40)
        return result
    monkeypatch.setattr(cli,"build_digest",build_then_cross)
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:sent.append)
    result=cli.dispatch(tmp_path,now=AT.replace(minute=39),clock=lambda:clock_value[0],
        code_sha="a"*40,config_hash="b"*64,slots=("14:30",),calendar_verified=True)
    assert [item["kind"] for item in result["notices"]]==["status"]
    assert [item.binding["kind"] for item in sent]==["status"]


@pytest.mark.parametrize("slots",[(),("14:50",),("18:00","18:00")])
def test_invalid_slot_selection_is_rejected_before_queue_or_configuration(cli,tmp_path,slots,monkeypatch):
    cli=cli()
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:pytest.fail("invalid selection must not load configuration"))
    with pytest.raises(ValueError,match="notification slots"):
        cli.dispatch(tmp_path,now=AT,code_sha="a"*40,config_hash="b"*64,slots=slots)
    assert list(tmp_path.iterdir())==[]


@pytest.mark.parametrize("outcome",["accepted","rejected","ambiguous"])
def test_dispatch_limits_actual_transport_attempts_even_when_unsuccessful(cli,tmp_path,monkeypatch,outcome):
    from app.workspace.local_notifications import NotificationQueue,SMTPConfig,DeliveryRejected
    cli=cli()
    (tmp_path/".local-live").touch()
    at=AT.replace(hour=10,minute=0)
    config=SMTPConfig(host="smtp.example.invalid",port=465,mode="ssl",username="owner@example.invalid",
                      password="synthetic-only",sender="owner@example.invalid",recipient="owner@example.invalid")
    queue=NotificationQueue(tmp_path)
    identifiers=[]
    for index,(slot,kind) in enumerate([*( (slot,"status") for slot in cli.MAIL_SLOTS ),("18:00","late")]):
        identifiers.append(queue.enqueue(subject="ETF研究状态",body="合成发送额度",now=at-timedelta(seconds=10-index),
            binding={"session":"2026-10-26","slot":slot,"kind":kind,
                     "generation":None if kind=="status" else 7,"bundle_id":None if kind=="status" else "d"*64,
                     "recipient_id":config.recipient_id}))
    sent=[]
    def transport(message):
        sent.append(message.notification_id)
        if outcome=="rejected":raise DeliveryRejected(retryable=True)
        if outcome=="ambiguous":raise TimeoutError("synthetic unknown result")
    monkeypatch.setattr(cli,"load_smtp_config",lambda root:(config,{"enabled":True,"owner_confirmed":True}))
    monkeypatch.setattr(cli,"SMTPTransport",lambda config:transport)
    result=cli.dispatch(tmp_path,now=at,code_sha="a"*40,config_hash="b"*64,calendar_verified=True)
    assert sent==identifiers[:4] and len(result["deliveries"])==4
    rows={row["notification_id"]:row for row in NotificationQueue(tmp_path).summary()}
    assert rows[identifiers[4]]["state"]=="READY" and rows[identifiers[4]]["attempts"]==0
    expected={"accepted":"ACCEPTED","rejected":"FAILED","ambiguous":"AMBIGUOUS"}[outcome]
    assert all(rows[identifier]["state"]==expected and rows[identifier]["attempts"]==1 for identifier in identifiers[:4])


@pytest.mark.skipif(sys.platform!="win32",reason="Windows task action contract")
@pytest.mark.parametrize("slots",[("18:00",),("11:40","14:30","14:45","18:00")])
@pytest.mark.parametrize("zone,offset,daylight,allowed", [
    ("China Standard Time", 8, "$false", True),
    ("Taipei Standard Time", 8, "$false", True),
    ("Singapore Standard Time", 8, "$false", False),
    ("Taipei Standard Time", 7, "$false", False),
    ("China Standard Time", 8, "$true", False),
    ("Taipei Standard Time", 8, "$null", False),
])
def test_registration_preview_passes_selected_slots_without_registering(
    tmp_path, slots, zone, offset, daylight, allowed
):
    import shutil,subprocess
    shell=shutil.which("pwsh") or shutil.which("powershell")
    assert shell
    root=Path(__file__).resolve().parents[2]
    (tmp_path/".local-live").touch()
    def quote(value):return "'"+str(value).replace("'","''")+"'"
    command="""
$ErrorActionPreference='Stop'
function Get-TimeZone {
    [pscustomobject]@{Id='%s'; BaseUtcOffset=[TimeSpan]::FromHours(%s); SupportsDaylightSavingTime=%s}
}
function Get-ScheduledTask { param($TaskName,$ErrorAction) $null }
function New-ScheduledTaskAction { param($Execute,$Argument,$WorkingDirectory) $global:captured=$Argument; [pscustomobject]@{Arguments=$Argument} }
$global:wakes=@()
function New-ScheduledTaskTrigger {
    param([switch]$Daily,$At)
    if (-not $Daily) { throw "Expected daily trigger" }
    $global:wakes+=[TimeSpan]::Parse($At).ToString()
    [pscustomobject]@{At=$At}
}
function New-ScheduledTaskSettingsSet { param($MultipleInstances,$ExecutionTimeLimit) [pscustomobject]@{Enabled=$true} }
function Register-ScheduledTask { throw 'must never register a task in this test' }
""" % (zone, offset, daylight)
    command+="& "+quote(root/"scripts"/"register_local_notification_task.ps1")
    command+=" -Python "+quote(sys.executable)+" -Workspace "+quote(root)+" -LocalRoot "+quote(tmp_path)
    command+=" -Slots @("+",".join(quote(slot) for slot in slots)+")\n"
    command+="@{args=$global:captured; wakes=$global:wakes} | ConvertTo-Json -Compress\n"
    result=subprocess.run([shell,"-NoProfile","-NonInteractive","-Command",command],capture_output=True,text=True,timeout=30)
    if not allowed:
        assert result.returncode != 0
        assert "fixed UTC+08" in result.stderr
        assert "PREVIEW ONLY" not in result.stdout
        return
    assert result.returncode==0,result.stderr
    preview=json.loads(result.stdout.splitlines()[-1])
    assert preview["args"].endswith(" --slots "+" ".join(slots))
    expected=[(datetime.strptime(slot,"%H:%M")+timedelta(minutes=i)).strftime("%H:%M:%S")
              for slot in slots for i in range(1 if slot=="18:00" else 11)]
    assert preview["wakes"]==expected
    assert len(set(expected))==len(expected)
    assert "PREVIEW ONLY" in result.stdout and "Registered DISABLED" not in result.stdout


@pytest.mark.parametrize("command", ["preview", "dispatch"])
def test_default_mail_identity_uses_registered_pair(cli, tmp_path, monkeypatch, command):
    from app.workspace import bundle_identity
    active = {"code_sha": "a"*40, "config_hash": "b"*64}
    monkeypatch.setattr(bundle_identity, "current_identity", lambda: active)
    seen = []

    def capture(root, **options):
        seen.append((options["code_sha"], options["config_hash"], options["dry_run"]))
        return {"state": "OK"}

    module = cli()
    monkeypatch.setattr(module, "dispatch", capture)
    assert module.main([command, "--root", str(tmp_path)]) == 0
    assert seen == [(active["code_sha"], active["config_hash"], command == "preview")]


@pytest.mark.parametrize("flags", [
    ["--code-sha", "a"*40],
    ["--config-hash", "b"*64],
    ["--code-sha", "0"*40, "--config-hash", "0"*64],
    [],
])
def test_dispatch_refuses_incomplete_unapproved_or_unavailable_identity(cli, tmp_path, monkeypatch, flags):
    from app.workspace import bundle_identity
    module = cli()

    def unavailable():
        raise ValueError("registry unavailable")

    monkeypatch.setattr(bundle_identity, "current_identity", unavailable)
    monkeypatch.setattr(module, "dispatch", lambda *a, **kw: pytest.fail("invalid identity reached dispatch"))
    assert module.main(["dispatch", "--root", str(tmp_path), *flags]) == 1


def test_dispatch_accepts_an_explicit_approved_pair(cli, tmp_path, monkeypatch):
    from app.workspace.bundle_identity import current_identity
    active = current_identity()
    module = cli()
    seen = []

    def capture(root, **options):
        seen.append((options["code_sha"], options["config_hash"]))
        return {"state": "OK"}

    monkeypatch.setattr(module, "dispatch", capture)
    args = ["dispatch", "--root", str(tmp_path), "--code-sha", active["code_sha"],
            "--config-hash", active["config_hash"]]
    assert module.main(args) == 0
    assert seen == [(active["code_sha"], active["config_hash"])]


@pytest.mark.parametrize("ready_at, expected", [(1, "normal"), (7, "normal"), (9, "normal"),
                                                 (10, "status"), (None, "status")])
def test_repeated_minute_checks_emit_one_event(cli, tmp_path, packet, ready_at, expected):
    module = cli()
    (tmp_path / ".local-live").touch()
    emissions = []
    for minute in range(11):
        if minute == ready_at:
            seed(tmp_path, *packet)
        result = module.dispatch(tmp_path, now=AT.replace(minute=30 + minute, second=2), dry_run=True,
                                 code_sha="a"*40, config_hash="b"*64, slots=("14:30",), calendar_verified=True)
        if result["queued"]:
            emissions.append(minute)
    # This fixture was received at 14:34, even when copied into the outbox earlier.
    assert emissions == [max(4, ready_at) if expected == "normal" else 10]
    previews = list((tmp_path / "preview").rglob("previews/*.json"))
    assert len(previews) == 1
    assert json.loads(previews[0].read_text("utf8"))["binding"]["kind"] == expected
