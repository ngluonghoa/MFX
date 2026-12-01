"""P0.55 strict cloud OAuth Drive native HTF adapter: hermetic offline tests."""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timezone
from io import StringIO
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch
from typing import Any
import copy
import json
import os
import re
import unittest

from mfx_cache.native_fx_htf import NativeFXBar, NativeFXBatch
from mfx_cache.native_htf_archive import plan_native_sealed
from tools.mfx_native_htf_drive_seal import (
    PrivateNativeDriveStore, audit_native_archive, commit_native_batch,
    CHUNK_FOLDER, MANIFEST_FOLDER,
)
from tools.run_mfx_native_htf_drive_commit import main

UTC = timezone.utc
NOW = datetime(2026,11,11,3,0,tzinfo=UTC)
HOURS = [
    "2026-11-10 12:00:00", "2026-11-10 16:00:00",
    "2026-11-10 20:00:00",
]
DAYS = ["2026-11-07","2026-11-09"]


def native(interval: str = "4h", *,
           symbol: str = "EUR/USD",
           labels: list[str] | None = None) -> NativeFXBatch:
    axis = ("UTC_INTRADAY_OPEN" if interval=="4h"
            else "EXCHANGE_LOCAL_SESSION_DATE")
    chosen = labels if labels is not None else (
        HOURS[:2] if interval=="4h" else DAYS)
    return NativeFXBatch(
        symbol=symbol, interval=interval,
        exchange_timezone="Australia/Sydney",
        time_reference=axis, incomplete_excluded=0,
        closed_bars=tuple(NativeFXBar(
            symbol=symbol, interval=interval, native_open_label=s,
            time_reference=axis, exchange_timezone="Australia/Sydney",
            open="1.10000",high="1.10500",
            low="1.09800",close="1.10200",
        ) for s in chosen),
    )


class FakeResponse:
    def __init__(self, payload: dict[str,Any]) -> None:
        self.payload=payload
    def raise_for_status(self) -> None:
        pass
    def json(self) -> dict[str,Any]:
        return self.payload


class FakeDrive:
    def __init__(self) -> None:
        self.objects: dict[str,dict[str,Any]] = {}
        self.names: dict[str,str] = {}
        self.parents: dict[str,str] = {}
        self.writes=0
        self.requests: list[tuple[str,dict[str,Any]]] = []

    def get(self, url: str, *, params: dict[str,Any],
            timeout: int) -> FakeResponse:
        assert url == "https://www.googleapis.com/drive/v3/files"
        self.requests.append((url,copy.deepcopy(params)))
        query=params["q"]
        match=re.search(r"name contains '([^']+)'",query)
        assert match
        prefix=match.group(1)
        folder=CHUNK_FOLDER if "chunk_" in prefix else MANIFEST_FOLDER
        selected=[
            {"id":ident,"name":name,
             "mimeType":"application/json","parents":[folder]}
            for name,ident in self.names.items()
            if name.startswith(prefix) and self.parents[ident]==folder
        ]
        return FakeResponse({"files":selected})

    def create(self, folder: str, name: str, body: dict[str,Any]) -> str:
        self.writes+=1
        ident="native-fake-id-"+str(self.writes)
        if name in self.names:
            raise AssertionError("fake Drive duplicate create")
        self.names[name]=ident
        self.parents[ident]=folder
        self.objects[ident]=copy.deepcopy(body)
        return ident

    def read(self, ident: str) -> dict[str,Any]:
        return copy.deepcopy(self.objects[ident])

    def add_other_m5(self) -> None:
        self.writes+=1
        ident="m5-fake-id-"+str(self.writes)
        name="MFX_TD_EURUSD_M5_V2_chunk_20261110T1800Z_hello.json"
        self.names[name]=ident
        self.parents[ident]=CHUNK_FOLDER
        self.objects[ident]={"source_interval":"M5"}


class P055NativeHTFDriveTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fake=FakeDrive()
        self.p_create=patch(
            "tools.mfx_native_htf_drive_seal._drive_create",
            side_effect=lambda session, folder, name, body:
                self.fake.create(folder,name,body))
        self.p_read=patch(
            "tools.mfx_native_htf_drive_seal._drive_get",
            side_effect=lambda session, ident:
                self.fake.read(ident))
        self.p_create.start()
        self.p_read.start()
        self.addCleanup(self.p_create.stop)
        self.addCleanup(self.p_read.stop)

    def store(self, interval: str="4h", symbol: str="EUR/USD"):
        return PrivateNativeDriveStore(
            self.fake,symbol=symbol,interval=interval)

    def test_01_real_adapter_root_h4_2_write_readbacks(self) -> None:
        r=commit_native_batch(self.store(),native())
        self.assertEqual(r.status,"NATIVE_BATCH_COMMITTED")
        self.assertEqual(r.newly_closed_native_bars,2)
        self.assertEqual(r.total_closed_native_bars,2)
        self.assertEqual(self.fake.writes,2)
        a=audit_native_archive(
            self.store(),symbol="EUR/USD",interval="4h")
        self.assertEqual((a.manifest_count,a.chunk_count),(1,1))
        self.assertEqual(a.uncommitted_chunk_names,())

    def test_02_d1_separate_scope_same_app_owned_drive_folder(self) -> None:
        commit_native_batch(self.store(),native())
        r=commit_native_batch(self.store("1day"),native("1day"))
        self.assertEqual(r.status,"NATIVE_BATCH_COMMITTED")
        self.assertEqual(self.fake.writes,4)
        self.assertEqual(
            len(self.store("1day").list_names("manifest")),1)
        self.assertEqual(
            len(self.store("4h").list_names("manifest")),1)
        self.assertNotEqual(
            self.store("4h").list_names("manifest")[0],
            self.store("1day").list_names("manifest")[0])

    def test_03_repeat_pair_is_idempotent_zero_new_objects(self) -> None:
        commit_native_batch(self.store(),native())
        before=self.fake.writes
        r=commit_native_batch(self.store(),native())
        self.assertEqual(r.status,"NO_NEW_CLOSED_NATIVE_BAR")
        self.assertEqual(r.newly_closed_native_bars,0)
        self.assertEqual(self.fake.writes,before)

    def test_04_append_h4_parent_sha_and_totals(self) -> None:
        first=commit_native_batch(self.store(),native())
        second=commit_native_batch(
            self.store(),native(labels=HOURS))
        self.assertEqual(second.status,"NATIVE_BATCH_COMMITTED")
        self.assertEqual(second.newly_closed_native_bars,1)
        self.assertEqual(second.total_closed_native_bars,3)
        self.assertNotEqual(first.manifest_sha256,second.manifest_sha256)
        current=audit_native_archive(
            self.store(),symbol="EUR/USD",interval="4h")
        self.assertEqual(current.manifest_count,2)
        self.assertEqual(current.last_manifest["batch_count"],2)

    def test_05_recover_exact_orphan_without_reupload(self) -> None:
        commit_native_batch(self.store(),native())
        state=audit_native_archive(
            self.store(),symbol="EUR/USD",interval="4h")
        plan=plan_native_sealed(
            native(labels=HOURS),previous=state.last_manifest)
        assert plan is not None
        self.fake.create(CHUNK_FOLDER,plan.chunk_name,plan.chunk)
        before=self.fake.writes
        r=commit_native_batch(self.store(),native(labels=HOURS))
        self.assertEqual(r.status,"RECOVERED_ORPHAN_AND_COMMITTED")
        self.assertEqual(self.fake.writes,before+1)

    def test_06_unexpected_orphan_is_quarantined_before_write(self) -> None:
        commit_native_batch(self.store(),native())
        state=audit_native_archive(
            self.store(),symbol="EUR/USD",interval="4h")
        plan=plan_native_sealed(
            native(labels=HOURS),previous=state.last_manifest)
        assert plan is not None
        self.fake.create(CHUNK_FOLDER,plan.chunk_name,plan.chunk)
        before=self.fake.writes
        with self.assertRaisesRegex(ValueError,"ORPHAN"):
            commit_native_batch(self.store(),native())
        self.assertEqual(self.fake.writes,before)

    def test_07_mutated_chunk_fails_closed_before_further_writes(self) -> None:
        commit_native_batch(self.store(),native())
        name=self.store().list_names("chunk")[0]
        ident=self.fake.names[name]
        self.fake.objects[ident]["bars"][0]["close"]="1.10300"
        before=self.fake.writes
        with self.assertRaises(ValueError):
            commit_native_batch(self.store(),native(labels=HOURS))
        self.assertEqual(self.fake.writes,before)

    def test_08_mutated_manifest_fails_closed(self) -> None:
        commit_native_batch(self.store(),native())
        name=self.store().list_names("manifest")[0]
        ident=self.fake.names[name]
        self.fake.objects[ident]["total_closed_native_bars"]=999
        with self.assertRaises(ValueError):
            audit_native_archive(
                self.store(),symbol="EUR/USD",interval="4h")

    def test_09_missing_chunk_is_explicit_failure(self) -> None:
        commit_native_batch(self.store(),native())
        name=self.store().list_names("chunk")[0]
        ident=self.fake.names.pop(name)
        self.fake.objects.pop(ident)
        with self.assertRaisesRegex(ValueError,"MISSING_REFERENCED_CHUNK"):
            audit_native_archive(
                self.store(),symbol="EUR/USD",interval="4h")

    def test_10_two_unknowable_orphans_abort_archive(self) -> None:
        for i in range(2):
            name="MFX_TD_EURUSD_H4_NATIVE_V1_chunk_20261110T1"+str(i)+"00UTC_"+str(i)*64+".json"
            self.fake.create(CHUNK_FOLDER,name,{"poison":i})
        with self.assertRaisesRegex(ValueError,"MULTIPLE_UNCOMMITTED"):
            audit_native_archive(
                self.store(),symbol="EUR/USD",interval="4h")

    def test_11_revised_overlap_refused_without_overwriting(self) -> None:
        commit_native_batch(self.store(),native())
        b=native(labels=HOURS)
        b=replace(b,closed_bars=(
            b.closed_bars[0],
            replace(b.closed_bars[1],close="1.10300"),
            b.closed_bars[2]))
        before=self.fake.writes
        with self.assertRaisesRegex(ValueError,"HISTORICAL_NATIVE_REVISION"):
            commit_native_batch(self.store(),b)
        self.assertEqual(self.fake.writes,before)

    def test_12_cross_pair_same_folder_cannot_be_read(self) -> None:
        commit_native_batch(self.store(),native())
        with self.assertRaisesRegex(ValueError,"READ_SCOPE_DENIED"):
            self.store(symbol="GBP/USD").read(
                "manifest",self.store().list_names("manifest")[0])

    def test_13_denies_unapproved_bucket_and_name(self) -> None:
        with self.assertRaisesRegex(ValueError,"BUCKET_DENIED"):
            self.store().list_names("M5")
        with self.assertRaisesRegex(ValueError,"WRITE_SCOPE_DENIED"):
            self.store().put_if_absent("chunk","bad.json",{})

    def test_14_existing_m5_objects_preserved_untouched(self) -> None:
        self.fake.add_other_m5()
        original=copy.deepcopy(self.fake.objects)
        self.assertEqual(self.store().list_names("chunk"),())
        self.assertEqual(self.store().list_names("manifest"),())
        commit_native_batch(self.store(),native())
        self.assertEqual(self.fake.objects["m5-fake-id-1"],
                         original["m5-fake-id-1"])
        self.assertEqual(len(self.store().list_names("chunk")),1)

    def test_15_drive_query_is_folder_and_prefix_scoped(self) -> None:
        self.store().list_names("chunk")
        query=self.fake.requests[-1][1]["q"]
        self.assertIn(CHUNK_FOLDER,query)
        self.assertIn("MFX_TD_EURUSD_H4_NATIVE_V1_chunk_",query)
        self.assertNotIn("M5_V2",query)

    def test_16_malformed_drive_json_response_is_rejected(self) -> None:
        with patch.object(self.fake,"get",
                          return_value=FakeResponse({"files":"wrong"})):
            with self.assertRaisesRegex(ValueError,"BAD_LIST"):
                self.store().list_names("chunk")

    def test_17_same_name_duplicate_drive_files_quarantined(self) -> None:
        item={"id":"id-1","name":"MFX_TD_EURUSD_H4_NATIVE_V1_chunk_a",
              "mimeType":"application/json","parents":[CHUNK_FOLDER]}
        with patch.object(self.fake,"get",
                          return_value=FakeResponse({"files":[item,item]})):
            with self.assertRaisesRegex(ValueError,"DUPLICATE_NAME"):
                self.store().list_names("chunk")

    def test_18_main_native_gate_off_never_uses_credentials(self) -> None:
        with patch.dict(os.environ,{"MFX_REAL_CACHE_ENABLED":"true",
              "MFX_V2_BATCH_CACHE_ACCEPTED":"true",
              "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED":"false"}),patch(
              "tools.run_mfx_native_htf_drive_commit._settings") as settings:
            output=StringIO()
            with redirect_stdout(output):
                main()
        settings.assert_not_called()
        self.assertIn("DISABLED_EXPLICIT_THREE_WAY_GATE",output.getvalue())

    def test_19_quota_no_headroom_does_not_fetch_or_touch_drive(self) -> None:
        with patch.dict(os.environ,{"MFX_REAL_CACHE_ENABLED":"true",
              "MFX_V2_BATCH_CACHE_ACCEPTED":"true",
              "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED":"true"}),patch(
              "tools.run_mfx_native_htf_drive_commit._settings",
              return_value=("fake",{},400)),patch(
              "tools.run_mfx_native_htf_drive_commit._usage",
              return_value=(6,8)),patch(
              "tools.run_mfx_native_htf_drive_commit._probe_one") as probe,patch(
              "tools.run_mfx_native_htf_drive_commit._session") as session:
            output=StringIO()
            with redirect_stdout(output):
                main()
        probe.assert_not_called()
        session.assert_not_called()
        self.assertIn("NO_PRICE_REQUESTS",output.getvalue())

    def test_20_second_provider_failure_prevents_any_drive_write(self) -> None:
        with patch.dict(os.environ,{"MFX_REAL_CACHE_ENABLED":"true",
              "MFX_V2_BATCH_CACHE_ACCEPTED":"true",
              "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED":"true"}),patch(
              "tools.run_mfx_native_htf_drive_commit._settings",
              return_value=("fake",{},400)),patch(
              "tools.run_mfx_native_htf_drive_commit._usage",
              side_effect=[(1,8),(2,8)]),patch(
              "tools.run_mfx_native_htf_drive_commit._probe_one",
              side_effect=[native(),ValueError("provider unsupported")]),patch(
              "tools.run_mfx_native_htf_drive_commit._session") as session:
            with self.assertRaisesRegex(ValueError,"provider unsupported"):
                main()
        session.assert_not_called()
        self.assertEqual(self.fake.writes,0)

    def test_21_success_main_seals_two_provider_native_series(self) -> None:
        with patch.dict(os.environ,{"MFX_REAL_CACHE_ENABLED":"true",
              "MFX_V2_BATCH_CACHE_ACCEPTED":"true",
              "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED":"true",
              "MFX_TWELVE_DATA_API_KEY":"TOPSECRET"}),patch(
              "tools.run_mfx_native_htf_drive_commit._settings",
              return_value=("TOPSECRET",{},400)),patch(
              "tools.run_mfx_native_htf_drive_commit._usage",
              side_effect=[(1,8),(2,8)]),patch(
              "tools.run_mfx_native_htf_drive_commit._probe_one",
              side_effect=[native(),native("1day")]),patch(
              "tools.run_mfx_native_htf_drive_commit._session",
              return_value=self.fake):
            out=StringIO()
            with redirect_stdout(out):
                main()
        s=out.getvalue()
        self.assertIn("NATIVE_H4_D1_DRIVE_PAIR_SHA_READBACK_PASS",s)
        self.assertIn("NATIVE_H4_D1_SEALED_BATCHES_COMMITTED",s)
        self.assertNotIn("TOPSECRET",s)
        self.assertNotIn("1.10000",s)
        self.assertEqual(self.fake.writes,4)
        for tf in ("4h","1day"):
            x=audit_native_archive(
                self.store(tf),symbol="EUR/USD",interval=tf)
            self.assertEqual(x.manifest_count,1)

    def test_22_workflow_is_manual_and_three_way_opt_in(self) -> None:
        y=Path(".github/workflows/mfx-native-htf-drive-commit.yml").read_text(
            encoding="utf-8")
        self.assertIn("workflow_dispatch:",y)
        self.assertNotIn("schedule:",y)
        self.assertIn("MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED",y)
        self.assertIn("mfx-twelvedata-private-cache",y)
        self.assertIn("run_mfx_native_htf_drive_commit",y)
        m5=Path(".github/workflows/twelve-data-cache.yml").read_text(
            encoding="utf-8")
        self.assertNotIn("MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED",m5)
        self.assertNotIn("run_mfx_native_htf_drive_commit",m5)


    def test_23_documented_zone_origin_survives_sealed_drive_readback(self) -> None:
        b=native("1day")
        b=replace(b,closed_bars=tuple(
            replace(row,exchange_timezone_origin=
                    "DOCUMENTED_TWELVE_DATA_FOREX_DEFAULT")
            for row in b.closed_bars))
        receipt=commit_native_batch(self.store("1day"),b)
        self.assertEqual(receipt.status,"NATIVE_BATCH_COMMITTED")
        state=audit_native_archive(
            self.store("1day"),symbol="EUR/USD",interval="1day")
        self.assertEqual(state.manifest_count,1)
        chunk=self.store("1day").read(
            "chunk",state.last_manifest["chunk_name"])
        self.assertEqual(
            chunk["bars"][0]["exchange_timezone_origin"],
            "DOCUMENTED_TWELVE_DATA_FOREX_DEFAULT")

    def test_24_unverified_zone_origin_denied_before_drive_mutation(self) -> None:
        b=native("4h")
        b=replace(b,closed_bars=(
            replace(b.closed_bars[0],exchange_timezone_origin="GUESS"),
            b.closed_bars[1]))
        with self.assertRaisesRegex(ValueError,"TIMEZONE_PROVENANCE_INVALID"):
            commit_native_batch(self.store(),b)
        self.assertEqual(self.fake.writes,0)


    def test_25_real_drive_broad_results_do_not_cross_native_scopes(self) -> None:
        # P0.57 replay: H4 was sealed on real Drive; D1 has no objects.
        # Mock a server list that returns same-folder siblings in addition
        # to names matching the requested native interval and bucket.
        self.fake.add_other_m5()
        self.fake.create(
            MANIFEST_FOLDER,
            "MFX_TD_EURUSD_M5_V2_manifest_20261110T1800Z_mock.json",
            {"source_interval":"M5"})
        old_m5=copy.deepcopy({
            name:self.fake.objects[ident]
            for name,ident in self.fake.names.items()
            if "_M5_V2_" in name
        })

        def broad_get(url: str, *, params: dict[str,Any],
                      timeout: int) -> FakeResponse:
            self.assertEqual(url,"https://www.googleapis.com/drive/v3/files")
            bucket="chunk" if "chunk_" in params["q"] else "manifest"
            folder=CHUNK_FOLDER if bucket=="chunk" else MANIFEST_FOLDER
            return FakeResponse({"files":[
                {"id":ident,"name":name,
                 "mimeType":"application/json","parents":[folder]}
                for name,ident in self.fake.names.items()
                if self.fake.parents[ident]==folder
            ]})

        with patch.object(self.fake,"get",side_effect=broad_get):
            a=commit_native_batch(self.store(),native("4h"))
            b=commit_native_batch(self.store("1day"),native("1day"))
            self.assertEqual((a.status,b.status),
                             ("NATIVE_BATCH_COMMITTED",)*2)
            self.assertEqual(
                audit_native_archive(self.store("4h"),
                  symbol="EUR/USD",interval="4h").manifest_count,1)
            self.assertEqual(
                audit_native_archive(self.store("1day"),
                  symbol="EUR/USD",interval="1day").manifest_count,1)
        for name,contents in old_m5.items():
            self.assertEqual(
                self.fake.objects[self.fake.names[name]],contents)

    def test_26_optional_list_parents_can_be_absent(self) -> None:
        # The folder is already constrained by the server-side query.
        plan=plan_native_sealed(native(),previous=None)
        assert plan is not None
        ident=self.fake.create(CHUNK_FOLDER,plan.chunk_name,plan.chunk)
        response=FakeResponse({"files":[{
            "id":ident,"name":plan.chunk_name,"mimeType":"application/json"
        }]})
        with patch.object(self.fake,"get",return_value=response):
            self.assertEqual(
                self.store().list_names("chunk"),(plan.chunk_name,))

    def test_27_wrong_parent_and_native_mime_still_fail_closed(self) -> None:
        name="MFX_TD_EURUSD_H4_NATIVE_V1_chunk_probe.json"
        wrong_parent={"id":"x","name":name,"mimeType":"application/json",
                      "parents":["unrelated-folder"]}
        wrong_mime={"id":"x","name":name,"mimeType":"text/plain",
                    "parents":[CHUNK_FOLDER]}
        for item,reason in (
            (wrong_parent,"P057_NATIVE_DRIVE_WRONG_PARENT"),
            (wrong_mime,"P057_NATIVE_DRIVE_BAD_NATIVE_MIME"),
        ):
            with self.subTest(reason=reason),patch.object(
                    self.fake,"get",
                    return_value=FakeResponse({"files":[item]})):
                with self.assertRaisesRegex(ValueError,reason):
                    self.store().list_names("chunk")

    def test_p299_exact_preflight_state_commits(self) -> None:
        commit_native_batch(self.store(), native())
        expected = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        receipt = commit_native_batch(self.store(), native(labels=HOURS),
                                      expected_state=expected)
        self.assertEqual(receipt.newly_closed_native_bars, 1)
        self.assertEqual(self.fake.writes, 4)

    def test_p299_parent_advanced_before_commit_no_rebase_or_write(self) -> None:
        commit_native_batch(self.store(), native(labels=HOURS[:1]))
        expected = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        commit_native_batch(self.store(), native())
        before = copy.deepcopy(self.fake.objects)
        with self.assertRaisesRegex(ValueError, "P299_NATIVE_COMMIT_PREDECESSOR_CHANGED"):
            commit_native_batch(self.store(), native(labels=HOURS), expected_state=expected)
        self.assertEqual(self.fake.writes, 4)
        self.assertEqual(self.fake.objects, before)

    def test_p299_stale_noop_also_rejects_changed_predecessor(self) -> None:
        expected = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        commit_native_batch(self.store(), native())
        with self.assertRaisesRegex(ValueError, "P299_NATIVE_COMMIT_PREDECESSOR_CHANGED"):
            commit_native_batch(self.store(), native(), expected_state=expected)
        self.assertEqual(self.fake.writes, 2)

    def test_p299_new_orphan_not_silently_adopted(self) -> None:
        commit_native_batch(self.store(), native())
        expected = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        plan = plan_native_sealed(native(labels=HOURS), previous=expected.last_manifest)
        assert plan is not None
        self.fake.create(CHUNK_FOLDER, plan.chunk_name, plan.chunk)
        with self.assertRaisesRegex(ValueError, "P299_NATIVE_COMMIT_PREDECESSOR_CHANGED"):
            commit_native_batch(self.store(), native(labels=HOURS), expected_state=expected)
        self.assertEqual(self.fake.writes, 3)
        self.assertEqual(len(self.store().list_names("manifest")), 1)

    def test_p300_incomplete_search_rejected_on_any_page(self) -> None:
        for flag in (True, "false", 0, None):
            with self.subTest(flag=flag), patch.object(
                    self.fake, "get", return_value=FakeResponse(
                        {"files": [], "incompleteSearch": flag})):
                with self.assertRaisesRegex(ValueError, "P300_NATIVE_DRIVE_INCOMPLETE_SEARCH"):
                    self.store().list_names("chunk")
        self.assertEqual(self.fake.writes, 0)
        with patch.object(self.fake, "get", side_effect=[
            FakeResponse({"files": [], "incompleteSearch": False, "nextPageToken": "p1"}),
            FakeResponse({"files": [], "incompleteSearch": True}),
        ]):
            with self.assertRaisesRegex(ValueError, "P300_NATIVE_DRIVE_INCOMPLETE_SEARCH"):
                self.store().list_names("chunk")

    def test_p300_pagination_token_cycle_rejected_immediately(self) -> None:
        pages = [FakeResponse({"files": [], "nextPageToken": token})
                 for token in ("p1", "p2", "p1")]
        with patch.object(self.fake, "get", side_effect=pages) as get:
            with self.assertRaisesRegex(ValueError, "P055_NATIVE_DRIVE_INVALID_PAGE_TOKEN"):
                self.store().list_names("chunk")
            self.assertEqual(get.call_count, 3)

    def test_p300_distinct_native_names_cannot_alias_same_file_id(self) -> None:
        a = {"id": "same-id", "name": "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_a.json",
             "mimeType": "application/json", "parents": [CHUNK_FOLDER]}
        b = {**a, "name": "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_b.json"}
        with patch.object(self.fake, "get", side_effect=[
            FakeResponse({"files": [a], "nextPageToken": "p1"}),
            FakeResponse({"files": [b]}),
        ]):
            with self.assertRaisesRegex(ValueError, "P300_NATIVE_DRIVE_DUPLICATE_ID"):
                self.store().list_names("chunk")

    def test_p300_complete_paginated_listing_accepts_distinct_ids(self) -> None:
        a = {"id": "id-a", "name": "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_a.json",
             "mimeType": "application/json", "parents": [CHUNK_FOLDER]}
        b = {**a, "id": "id-b", "name": "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_b.json"}
        with patch.object(self.fake, "get", side_effect=[
            FakeResponse({"files": [b], "nextPageToken": "p1", "incompleteSearch": False}),
            FakeResponse({"files": [a]}),
        ]) as get:
            self.assertEqual(self.store().list_names("chunk"), (a["name"], b["name"]))
            self.assertIn("incompleteSearch", get.call_args_list[0].kwargs["params"]["fields"])
            self.assertEqual(get.call_args_list[1].kwargs["params"]["pageToken"], "p1")

    def test_p301_manual_writer_rechecks_both_preflights_before_commit(self) -> None:
        target = "tools.run_mfx_native_htf_drive_commit"
        h = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        d = audit_native_archive(self.store("1day"), symbol="EUR/USD", interval="1day")
        changed = replace(d, chunk_count=1, uncommitted_chunk_names=("racing_chunk",))
        with patch.dict(os.environ, {
            "MFX_REAL_CACHE_ENABLED": "true",
            "MFX_V2_BATCH_CACHE_ACCEPTED": "true",
            "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED": "true",
        }), patch(target+"._settings", return_value=("FAKE", {}, 400)), patch(
            target+"._usage", side_effect=[(1, 400), (2, 400)]), patch(
            target+"._probe_one", side_effect=[native(), native("1day")]), patch(
            target+"._session", return_value=self.fake), patch(
            target+".audit_native_archive", side_effect=[h, d, h, changed]), patch(
            target+".commit_native_batch") as commit:
            with self.assertRaisesRegex(ValueError, "P301_MANUAL_NATIVE_PREFLIGHT_CHANGED"):
                main()
            commit.assert_not_called()
        self.assertEqual(self.fake.writes, 0)

    def test_p301_manual_writer_passes_each_exact_preflight(self) -> None:
        target = "tools.run_mfx_native_htf_drive_commit"
        h = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        d = audit_native_archive(self.store("1day"), symbol="EUR/USD", interval="1day")
        seen = []
        def bound(store, batch, *, expected_state):
            self.assertEqual(expected_state, h if batch.interval == "4h" else d)
            seen.append(batch.interval)
            return commit_native_batch(store, batch, expected_state=expected_state)
        with patch.dict(os.environ, {
            "MFX_REAL_CACHE_ENABLED": "true",
            "MFX_V2_BATCH_CACHE_ACCEPTED": "true",
            "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED": "true",
        }), patch(target+"._settings", return_value=("FAKE", {}, 400)), patch(
            target+"._usage", side_effect=[(1, 400), (2, 400)]), patch(
            target+"._probe_one", side_effect=[native(), native("1day")]), patch(
            target+"._session", return_value=self.fake), patch(
            target+".commit_native_batch", side_effect=bound):
            with redirect_stdout(StringIO()):
                main()
        self.assertEqual(seen, ["4h", "1day"])
        self.assertEqual(self.fake.writes, 4)

    def test_p303_duplicate_chunk_list_not_silently_collapsed(self) -> None:
        commit_native_batch(self.store(), native())
        store = self.store()
        manifests = store.list_names("manifest")
        chunk = store.list_names("chunk")[0]
        with patch.object(store, "list_names", side_effect=[manifests, (chunk, chunk)]), patch.object(
                store, "read") as read:
            with self.assertRaisesRegex(ValueError, "P303_NATIVE_ARCHIVE_DUPLICATE_LISTING_NAME"):
                audit_native_archive(store, symbol="EUR/USD", interval="4h")
            read.assert_not_called()

    def test_p303_wrong_scope_and_malformed_list_refused_before_read(self) -> None:
        for listing in (["MFX_TD_EURUSD_H4_NATIVE_V1_chunk_a.json"],
                        ("MFX_TD_EURUSD_D1_NATIVE_V1_chunk_a.json",), (None,)):
            store = self.store()
            with self.subTest(listing=listing), patch.object(
                    store, "list_names", side_effect=[(), listing]), patch.object(store, "read") as read:
                with self.assertRaisesRegex(ValueError, "P303_NATIVE_ARCHIVE_LISTING_SCOPE_OR_SHAPE"):
                    audit_native_archive(store, symbol="EUR/USD", interval="4h")
                read.assert_not_called()

    def test_p303_unordered_valid_listing_audits_in_canonical_order(self) -> None:
        commit_native_batch(self.store(), native())
        commit_native_batch(self.store(), native(labels=HOURS))
        store = self.store()
        expected = audit_native_archive(store, symbol="EUR/USD", interval="4h")
        original = store.list_names
        with patch.object(store, "list_names", side_effect=lambda bucket: tuple(reversed(original(bucket)))):
            self.assertEqual(audit_native_archive(store, symbol="EUR/USD", interval="4h"), expected)


    def test_p315_new_chunk_during_full_audit_denies_stale_state(self) -> None:
        commit_native_batch(self.store(), native())
        store = self.store()
        listing = store.list_names
        manifests, chunks = listing("manifest"), listing("chunk")
        read = store.read
        # Script the archive view only; actual bodies were already sealed.
        values = {("manifest", n): read("manifest", n) for n in manifests}
        values.update({("chunk", n): read("chunk", n) for n in chunks})
        with patch.object(store, "list_names", side_effect=[
                manifests, chunks, manifests,
                chunks + ("MFX_TD_EURUSD_H4_NATIVE_V1_chunk_race.json",)]), patch.object(
                store, "read", side_effect=lambda bucket, name: values[(bucket, name)]):
            with self.assertRaisesRegex(ValueError, "P315_NATIVE_LIST_CHANGED_DURING_AUDIT"):
                audit_native_archive(store, symbol="EUR/USD", interval="4h")
        self.assertEqual(self.fake.writes, 2)

    def test_p315_empty_archive_cannot_hide_new_manifest(self) -> None:
        store = self.store()
        with patch.object(store, "list_names", side_effect=[
                (), (), ("MFX_TD_EURUSD_H4_NATIVE_V1_manifest_race.json",)]):
            with self.assertRaisesRegex(ValueError, "P315_NATIVE_LIST_CHANGED_DURING_AUDIT"):
                audit_native_archive(store, symbol="EUR/USD", interval="4h")
        self.assertEqual(self.fake.writes, 0)


    def test_p317_existing_same_name_typed_json_drift_is_rejected(self) -> None:
        name = "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_exact.json"
        self.fake.create(CHUNK_FOLDER, name, {"may_trade": 0, "orders": False})
        with self.assertRaisesRegex(ValueError, "P055_NATIVE_EXISTING_OBJECT_MUTATED"):
            self.store().put_if_absent("chunk", name, {"may_trade": False, "orders": 0})
        self.assertEqual(self.fake.writes, 1)

    def test_p317_fresh_create_typed_readback_drift_is_rejected(self) -> None:
        name = "MFX_TD_EURUSD_H4_NATIVE_V1_chunk_exact.json"
        with patch("tools.mfx_native_htf_drive_seal._drive_get",
                   return_value={"may_trade": 0, "orders": False}):
            with self.assertRaisesRegex(ValueError, "P055_NATIVE_NEW_OBJECT_READBACK_MISMATCH"):
                self.store().put_if_absent("chunk", name, {"may_trade": False, "orders": 0})
        self.assertEqual(self.fake.writes, 1)

    def test_p332_full_audit_rejects_typed_chunk_digest_drift(self) -> None:
        commit_native_batch(self.store(), native())
        chunk_name = self.store().list_names("chunk")[0]
        ident = self.fake.names[chunk_name]
        original = copy.deepcopy(self.fake.objects[ident])
        for field, alias in (("broker_orders", False),
                             ("approved_numeric_signals", 0)):
            with self.subTest(field=field):
                changed = copy.deepcopy(original)
                changed[field] = alias
                # Python equality aliases bool/int; canonical JSON SHA does not.
                self.assertEqual(changed, original)
                self.fake.objects[ident] = changed
                with self.assertRaisesRegex(
                        ValueError, "P055_HISTORY_CHAIN_OR_CONTENT_MISMATCH"):
                    audit_native_archive(
                        self.store(), symbol="EUR/USD", interval="4h")
        self.fake.objects[ident] = original
        state = audit_native_archive(
            self.store(), symbol="EUR/USD", interval="4h")
        self.assertEqual((state.manifest_count, state.chunk_count), (1, 1))
        self.assertEqual(self.fake.writes, 2)

    def test_p334_commit_readback_typed_drift_blocks_next_stage(self) -> None:
        for bucket in ("chunk", "manifest"):
            with self.subTest(bucket=bucket):
                self.fake = FakeDrive()
                store = self.store()
                real_read = store.read
                armed = False
                real_put = store.put_if_absent

                def put(kind, name, body):
                    nonlocal armed
                    real_put(kind, name, body)
                    if kind == bucket:
                        armed = True

                def read(kind, name):
                    nonlocal armed
                    value = real_read(kind, name)
                    if armed and kind == bucket:
                        armed = False
                        value["broker_orders"] = False
                    return value

                with patch.object(store, "put_if_absent", side_effect=put), \
                        patch.object(store, "read", side_effect=read):
                    with self.assertRaisesRegex(
                            ValueError, "P055_" + bucket.upper() + "_READBACK_MISMATCH"):
                        commit_native_batch(store, native())
                self.assertEqual(self.fake.writes, 1 if bucket == "chunk" else 2)
                self.assertEqual(len(store.list_names("manifest")),
                                 0 if bucket == "chunk" else 1)

    def test_p331_budget_refuses_first_mutation(self) -> None:
        for deadline in (None, "bad", "700000000000", "2000000000000"):
            env = {"MFX_P331_NATIVE_BUDGET_REQUIRED": "true"}
            if deadline is not None:
                env["MFX_P331_NATIVE_JOB_DEADLINE_NS"] = deadline
            with self.subTest(deadline=deadline), patch.dict(
                    os.environ, env, clear=True), patch(
                    "tools.mfx_native_htf_drive_seal.monotonic_ns",
                    side_effect=[100_000_000_000, 101_000_000_000]):
                with self.assertRaisesRegex(ValueError, "P331_NATIVE_WRITE_"):
                    commit_native_batch(self.store(), native())
                self.assertEqual(self.fake.writes, 0)

    def test_p331_measured_audit_reserve_can_exceed_floor(self) -> None:
        env = {"MFX_P331_NATIVE_BUDGET_REQUIRED": "true",
               "MFX_P331_NATIVE_JOB_DEADLINE_NS": "1100000000000"}
        with patch.dict(os.environ, env, clear=True), patch(
                "tools.mfx_native_htf_drive_seal.monotonic_ns",
                side_effect=[100_000_000_000, 400_000_000_000]):
            with self.assertRaisesRegex(ValueError,
                                        "P331_NATIVE_WRITE_BUDGET_INSUFFICIENT_NO_WRITE"):
                commit_native_batch(self.store(), native())
        self.assertEqual(self.fake.writes, 0)

    def test_p331_adequate_budget_preserves_full_commit(self) -> None:
        env = {"MFX_P331_NATIVE_BUDGET_REQUIRED": "true",
               "MFX_P331_NATIVE_JOB_DEADLINE_NS": "1000000000000"}
        with patch.dict(os.environ, env, clear=True), patch(
                "tools.mfx_native_htf_drive_seal.monotonic_ns",
                side_effect=[100_000_000_000, 101_000_000_000]):
            receipt = commit_native_batch(self.store(), native())
        self.assertEqual(receipt.status, "NATIVE_BATCH_COMMITTED")
        self.assertEqual(self.fake.writes, 2)
        state = audit_native_archive(self.store(), symbol="EUR/USD", interval="4h")
        self.assertEqual((state.manifest_count, state.chunk_count), (1, 1))

    def test_p331_incremental_workflow_retains_schedule_and_budget(self) -> None:
        y = Path(".github/workflows/mfx-native-htf-incremental-commit.yml").read_text(
            encoding="utf-8")
        self.assertIn('cron: "25 * * * *"', y)
        self.assertIn("cancel-in-progress: false", y)
        self.assertIn("queue: max", y)
        self.assertIn("timeout-minutes: 25", y)
        self.assertIn('MFX_P331_NATIVE_BUDGET_REQUIRED: "true"', y)
        self.assertIn("MFX_P331_NATIVE_JOB_DEADLINE_NS=", y)
        self.assertIn("time.monotonic_ns()", y)
        self.assertLess(y.index("MFX_P331_NATIVE_JOB_DEADLINE_NS="),
                        y.index("Checkout protected MFX source"))


if __name__=="__main__":
    unittest.main()
