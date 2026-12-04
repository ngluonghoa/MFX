"""Exact longitudinal synthetic maturity accounting; no market data."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p847_sim_holdout_maturity as maturity
from mfx_research.unified_modes import MfxMode

LONG = "ENTRY_LONG_CANDIDATE"


def _event(identity, decision=1):
    return ns(fold_index=2, event_id=identity, decision=decision)


def _cohort(label, selected, complete=()):
    return ns(fold_index=2, label=label, role=LONG, selected=selected,
              complete=complete, unresolved=tuple(i for i in selected if i not in complete))


def _report(events, cohorts=()):
    return ns(events=tuple(events), cohorts=tuple(cohorts))


class TestHoldoutMaturity(unittest.TestCase):
    def test_p847_first_event_origin_is_not_recounted_and_clock_cannot_drift(self):
        a, b = _event("a"), _event("b", 2)
        old = _report((a,))
        new = _report((a, b))
        self.assertEqual(maturity._event_origins((old, new, new)), {(2,"a"):0,(2,"b"):1})
        for bad in (_report((b,)), _report((_event("a",2),)), _report((a,a))):
            with self.assertRaisesRegex(ValueError,"P847"):
                maturity._event_origins((old,bad))


    def test_p848_membership_inventory_preserves_multiple_labels_and_rejects_drift(self):
        events=(_event("a"),_event("b",2))
        a,b=_cohort("B2",("a","b"),("a",)),_cohort("B3",("a",))
        self.assertEqual(maturity._member_index(_report(events,(a,b))),
                         {(2,"B2",LONG,"a"):True,(2,"B2",LONG,"b"):False,(2,"B3",LONG,"a"):False})
        for bad in ((a,a),(_cohort("B2",("a","a")),),(_cohort("B2",("c",)),),
                    (ns(**{**vars(a),"unresolved":("a","b")}),)):
            with self.assertRaisesRegex(ValueError,"P848"):
                maturity._member_index(_report(events,bad))


    def test_p849_tracks_first_positions_and_refuses_lost_or_regressed_members(self):
        a,b=(2,"B2",LONG,"a"),(2,"B2",LONG,"b")
        old={a:False}
        mid={a:True,b:False}
        new={a:True,b:True}
        self.assertEqual(maturity._member_paths((old,mid,new)),{a:(0,1),b:(1,2)})
        for bad in ({a:False,b:True},{b:True},{a:1,b:True}):
            with self.assertRaisesRegex(ValueError,"P849"):
                maturity._member_paths((mid,bad))


    def test_p850_distinguishes_later_selection_of_old_event_from_new_event(self):
        a,b,c,d=((2,"B2",LONG,x) for x in "abcd")
        paths={a:(0,1),b:(1,1),c:(1,None),d:(0,0)}
        origins={(2,"a"):0,(2,"b"):0,(2,"c"):1,(2,"d"):0}
        self.assertEqual(maturity._origin_classes(paths,origins),{
            a:("INITIAL_SELECTION","LATER_OBSERVED_COMPLETE"),
            b:("PREVIOUS_EVENT_LATER_SELECTION","COMPLETE_AT_FIRST_SELECTION"),
            c:("NEW_EVENT_SELECTION","UNRESOLVED_AT_END"),
            d:("INITIAL_SELECTION","COMPLETE_AT_FIRST_SELECTION")})
        with self.assertRaisesRegex(ValueError,"P850"):
            maturity._origin_classes(paths,{**origins,(2,"a"):1})


    def test_p851_completion_windows_are_observation_bounds_not_exact_fill_times(self):
        paths={1:(0,0),2:(0,1),3:(1,None)}
        rows=maturity._completion_windows(paths,("2026-01-01T01:00Z","2026-01-01T02:00Z"))
        self.assertEqual([row["members"] for row in rows],[1,1,1])
        self.assertIsNone(rows[0]["previous_cutoff_utc"])
        self.assertIsNone(rows[-1]["observed_by_utc"])
        self.assertEqual(rows[1]["interpretation"],"FIRST_OBSERVED_IN_SERIES")
        for bad in ((),("b","a"),("a","a"),("a",)):
            with self.assertRaisesRegex(ValueError,"P851"):
                maturity._completion_windows(paths,bad)


    def test_p852_empty_group_is_not_absence_and_categories_conserve_members(self):
        a=(2,"B2",LONG,"a")
        reports=(_report((_event("a"),),(_cohort("B2",("a",)),)),
                 _report((_event("a"),),(_cohort("B2",("a",),("a",)),_cohort("B3",()))))
        rows=maturity._group_summary({a:(0,1)},{a:("INITIAL_SELECTION","LATER_OBSERVED_COMPLETE")},reports)
        self.assertEqual([(r["group"][1],r["present_positions"],r["members"]) for r in rows],
                         [("B2",(0,1),1),("B3",(1,),0)])
        with self.assertRaisesRegex(ValueError,"P852"):
            maturity._group_summary({a:(0,1)},{},reports)


    def test_p853_unique_event_completion_uses_first_label_completion_not_member_sum(self):
        paths={(2,"B2",LONG,"a"):(0,2),(2,"B3",LONG,"a"):(1,1),
               (2,"B2",LONG,"b"):(1,None),(3,"B2",LONG,"a"):(2,None)}
        events=maturity._unique_event_paths(paths)
        self.assertEqual(events,{(2,"a"):(0,1),(2,"b"):(1,None),(3,"a"):(2,None)})
        self.assertEqual(maturity._path_totals(paths),{
            "ever_selected":4,"ever_observed_complete":2,"unresolved_at_end":2})
        self.assertEqual(maturity._path_totals(events),{
            "ever_selected":3,"ever_observed_complete":1,"unresolved_at_end":2})


    def test_p854_reconciles_edge_local_counts_without_double_counting_global_events(self):
        paths={(2,"B2",LONG,"a"):(0,1),(2,"B3",LONG,"a"):(0,2)}
        events=maturity._unique_event_paths(paths)
        edge={"cohorts":{"new_complete_memberships":1,"new_complete_unique_events":1}}
        rows=maturity._edge_reconciliation(paths,events,(edge,edge))
        self.assertEqual([r["first_complete_unique_events"] for r in rows],[1,0])
        with self.assertRaisesRegex(ValueError,"P854"):
            maturity._edge_reconciliation(paths,events,(edge,{"cohorts":{}}))


    def test_p855_real_nested_holdouts_bind_longitudinal_census_without_event_ids(self):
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
        arguments=(old,new)
        artifacts=tuple(run_validation_artifact(MfxMode.VALIDATION,*args) for args in arguments)
        result=maturity.compare_holdout_maturity(MfxMode.VALIDATION,artifacts,arguments)
        final=new[0].holdout_report
        self.assertEqual(sum(result["observed_events_by_position"]),len(final.events))
        self.assertEqual(result["member_totals"]["ever_selected"],sum(len(row.selected) for row in final.cohorts))
        self.assertEqual(result["member_totals"]["ever_observed_complete"],sum(len(row.complete) for row in final.cohorts))
        self.assertNotEqual(result["nodes"][0]["artifact_sha256"],result["nodes"][1]["artifact_sha256"])
        for event in final.events:
            self.assertNotIn(event.event_id,str(result))
        self.assertEqual(result["action"],"NO_SIGNAL")
        self.assertFalse(result["human_nonexposure_verified"] or result["market_oos_verified"]
                         or result["release_ready"] or result["parameter_selection_authorized"])


    def test_p856_maturity_export_requires_independent_exact_bounded_rebuild(self):
        report={"action":"NO_SIGNAL","market_oos_verified":False,
                "member_totals":{"ever_selected":3,"ever_observed_complete":1}}
        args=(MfxMode.VALIDATION,(b"a",b"b"),((),()))
        expected=maturity._encode_maturity(report)
        with patch.object(maturity,"compare_holdout_maturity",return_value=report) as build:
            self.assertEqual(maturity.verify_holdout_maturity(expected,*args),expected)
            build.assert_called_once_with(*args)
            for bad in (expected+b" ",expected.replace(b"false",b"true"),
                        expected.replace(b'"ever_selected":3',b'"ever_selected":4')):
                with self.assertRaisesRegex(ValueError,"P856_EXACT"):
                    maturity.verify_holdout_maturity(bad,*args)
            for bad in (b"",bytearray(expected),b"x"*(maturity._MAX_MATURITY_BYTES+1)):
                with self.assertRaisesRegex(ValueError,"P856_BOUNDED"):
                    maturity.verify_holdout_maturity(bad,*args)
        with self.assertRaisesRegex(ValueError,"P856_MATURITY_TOO_LARGE"):
            maturity._encode_maturity({"x":"a"*maturity._MAX_MATURITY_BYTES})
