"""Nested holdout continuation checks; all fixtures are synthetic."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p837_sim_holdout_extension as extension
from mfx_research.unified_modes import MfxMode

CLOCK = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _args(end, count=1, *, start=CLOCK+timedelta(minutes=5), scope="fixed", inputs=()):
    window = ns(frozen_at=CLOCK, start=start, end=end)
    freeze = ns(**{name: scope for name in extension._FIXED}, event_count=count)
    return (None, freeze, window, *("fixed",)*9, None, inputs)


class TestHoldoutExtension(unittest.TestCase):
    def test_p837_requires_strict_clock_and_unchanged_frozen_development(self):
        a = _args(CLOCK+timedelta(hours=1))
        b = _args(CLOCK+timedelta(hours=2))
        extension._fixed_scope(a, b)
        for bad in (a, _args(CLOCK+timedelta(minutes=30)),
                    _args(b[2].end, start=CLOCK+timedelta(minutes=10)),
                    _args(b[2].end, scope="changed"), (*b[:3], "changed", *b[4:])):
            with self.assertRaisesRegex(ValueError, "P837"):
                extension._fixed_scope(a, bad)


    def test_p838_requires_exact_append_and_matching_cutoffs(self):
        a = _args(CLOCK+timedelta(hours=1))
        b = _args(CLOCK+timedelta(hours=2))
        old = ns(decision=a[2].end, bars=(1,))
        new = ns(decision=b[2].end, bars=(1, 2))
        with patch.object(extension, "_seal_archive", side_effect=(old, new)), patch.object(
                extension, "_require_archive_extension") as gate:
            extension._archive_link(a, b)
        gate.assert_called_once_with(old, new)
        for bad in (ns(decision=b[2].end, bars=(1,)), ns(decision=a[2].end, bars=(1, 2))):
            with patch.object(extension, "_seal_archive", side_effect=(old, bad)), patch.object(
                    extension, "_require_archive_extension"), self.assertRaisesRegex(ValueError, "P838"):
                extension._archive_link(a, b)
        with patch.object(extension, "_seal_archive", side_effect=(old, new)), patch.object(
                extension, "_require_archive_extension", side_effect=ValueError("P636_ARCHIVE_PREFIX_CHANGED")):
            with self.assertRaisesRegex(ValueError, "P636"):
                extension._archive_link(a, b)


    def test_p839_rejects_changed_or_backdated_event_inputs(self):
        end = CLOCK+timedelta(hours=1)
        first = ns(decision=CLOCK+timedelta(minutes=30), terms="original")
        second = ns(decision=end, terms="new")
        a = _args(end, inputs=(first,))
        b = _args(end+timedelta(hours=1), 2, inputs=(first, second))
        extension._input_link(a, b)
        for bad in (_args(b[2].end, 2, inputs=(second, first)),
                    _args(b[2].end, 2, inputs=(first,)),
                    _args(b[2].end, 2, inputs=(first, ns(decision=first.decision)))):
            with self.assertRaisesRegex(ValueError, "P839"):
                extension._input_link(a, bad)


    def test_p840_preserves_event_identity_and_complete_partition(self):
        end = CLOCK+timedelta(hours=1)
        def event(name, decision, partition):
            return ns(fold_index=2, event_id=name, decision=decision, partition=partition)
        a = event("a", CLOCK, "VALIDATION")
        b = event("b", CLOCK+timedelta(minutes=30), "PURGED_VALIDATION_BOUNDARY")
        matured = event("b", b.decision, "VALIDATION")
        c = event("c", end, "VALIDATION_UNRESOLVED")
        old = ns(events=(a,b))
        self.assertEqual(extension._event_link(old, ns(events=(a,matured,c)), end),
                         ((a,a),(b,matured)))
        for rows in ((a,), (b,a), (event("a", CLOCK, "VALIDATION_UNRESOLVED"), b),
                     (a,b,event("c", CLOCK, "VALIDATION"))):
            with self.assertRaisesRegex(ValueError, "P840"):
                extension._event_link(old, ns(events=rows), end)


    def test_p841_preserves_historical_label_state_and_completed_outcome(self):
        from mfx_research.p697_sim_walk_validation_report import SimValidationLabel
        a = SimValidationLabel(2,"a",CLOCK,"B2","ENTRY_LONG_CANDIDATE","OBSERVED",
                               "VALIDATION", (Decimal("1"), None))
        b = replace(a, signed_mid=(Decimal("1"), Decimal("2")))
        old = ns(events=(ns(fold_index=2,event_id="a"),), labels=(a,))
        extension._label_link(old, ns(labels=(b,)))
        for rows in ((), (b,b), (replace(b, role="WATCH"),),
                     (replace(b,signed_mid=(Decimal("2"), None)),),
                     (b,replace(b,label="S2"))):
            with self.assertRaisesRegex(ValueError, "P841"):
                extension._label_link(old, ns(labels=rows))


    def test_p842_preserves_cohort_prefix_and_deduplicates_new_completion_events(self):
        def row(label, selected, excluded, complete):
            return ns(fold_index=2,label=label,role="ENTRY_LONG_CANDIDATE",
                      selected=selected,overlap_excluded=excluded,complete=complete)
        a = row("B2",("a",),(),())
        b = row("B3",("a",),(),())
        old = ns(cohorts=(a,b))
        new = ns(cohorts=(row("B2",("a","c"),("b",),("a",)),
                          row("B3",("a",),(),("a",))))
        self.assertEqual(extension._cohort_link(old,new),
                         {"new_complete_memberships":2,"new_complete_unique_events":1})
        for bad in (ns(cohorts=()), ns(cohorts=(a,a)),
                    ns(cohorts=(row("B2",("c",),(),()),b))):
            with self.assertRaisesRegex(ValueError,"P842"):
                extension._cohort_link(old,bad)
        with self.assertRaisesRegex(ValueError,"P842"):
            extension._cohort_link(new,old)


    def test_p843_partition_summary_counts_retained_maturation_and_new_events_separately(self):
        a=ns(partition="PURGED_VALIDATION_BOUNDARY")
        b=ns(partition="VALIDATION")
        c=ns(partition="VALIDATION_UNRESOLVED")
        result=extension._partition_summary(((a,b),(b,b)),(c,))
        self.assertEqual(result,{"retained_events":2,"appended_events":1,
            "partition_transitions":(
                {"before":"PURGED_VALIDATION_BOUNDARY","after":"VALIDATION","count":1},
                {"before":"VALIDATION","after":"VALIDATION","count":1}),
            "appended_partitions":{"VALIDATION_UNRESOLVED":1}})


    def test_p844_independent_rebuild_precedes_all_adjacent_continuity_checks(self):
        mode=MfxMode.VALIDATION
        args=(("a",),("b",),("c",))
        artifacts=(b"a",b"b",b"c")
        with patch.object(extension.series,"_rebuild_series",return_value=("verified",)) as rebuild, patch.object(
                extension.series,"_nodes",return_value=("nodes",)) as nodes, patch.object(
                extension,"_link",side_effect=({"a":1},{"b":2})) as link:
            self.assertEqual(extension._verified_links(mode,artifacts,args),
                             (("nodes",),({"a":1},{"b":2})))
        rebuild.assert_called_once_with(mode,artifacts,args)
        nodes.assert_called_once_with(artifacts,args,("verified",))
        self.assertEqual([c.args for c in link.call_args_list],[(args[0],args[1]),(args[1],args[2])])
        with patch.object(extension.series,"_rebuild_series",side_effect=ValueError("bad evidence")), patch.object(
                extension,"_link") as link, self.assertRaisesRegex(ValueError,"bad evidence"):
            extension._verified_links(mode,artifacts,args)
        link.assert_not_called()


    def test_p845_real_nested_holdout_extension_binds_distinct_artifacts_and_keeps_no_signal(self):
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old=TestHoldoutComparison()._actual()
        window=replace(old[2],end=old[2].end+timedelta(minutes=5))
        freeze=seal_holdout_freeze(window,*old[3:12])
        later=m5_source(319)
        evidence=compute_holdout_evidence(freeze,window,*old[3:12],later,old[13])
        new=(evidence,freeze,window,*old[3:12],later,old[13])
        mode=MfxMode.VALIDATION
        artifacts=tuple(run_validation_artifact(mode,*args) for args in (old,new))
        report=extension.compare_holdout_extension(mode,artifacts,(old,new))
        self.assertNotEqual(report["nodes"][0]["artifact_sha256"],report["nodes"][1]["artifact_sha256"])
        self.assertEqual(report["links"][0]["previous_end_utc"],old[2].end.isoformat())
        self.assertEqual(report["links"][0]["current_end_utc"],window.end.isoformat())
        self.assertEqual(report["links"][0]["events"]["retained_events"],len(old[0].holdout_report.events))
        self.assertEqual(report["action"],"NO_SIGNAL")
        self.assertFalse(report["human_nonexposure_verified"] or report["market_oos_verified"]
                         or report["release_ready"] or report["parameter_selection_authorized"])


    def test_p846_canonical_extension_rebuild_rejects_forged_clock_and_authority(self):
        report={"action":"NO_SIGNAL","human_nonexposure_verified":False,
                "links":[{"previous_end_utc":"a","current_end_utc":"b"}]}
        args=(MfxMode.VALIDATION,(b"a",b"b"),((),()))
        expected=extension._encode_extension(report)
        with patch.object(extension,"compare_holdout_extension",return_value=report) as build:
            self.assertEqual(extension.verify_holdout_extension(expected,*args),expected)
            build.assert_called_once_with(*args)
            for bad in (expected+b" ",expected.replace(b"false",b"true"),
                        expected.replace(b'"current_end_utc":"b"',b'"current_end_utc":"a"')):
                with self.assertRaisesRegex(ValueError,"P846_EXACT"):
                    extension.verify_holdout_extension(bad,*args)
            for bad in (b"",bytearray(expected),b"x"*(extension._MAX_EXTENSION_BYTES+1)):
                with self.assertRaisesRegex(ValueError,"P846_BOUNDED"):
                    extension.verify_holdout_extension(bad,*args)
        with self.assertRaisesRegex(ValueError,"P846_EXTENSION_TOO_LARGE"):
            extension._encode_extension({"x":"a"*extension._MAX_EXTENSION_BYTES})
