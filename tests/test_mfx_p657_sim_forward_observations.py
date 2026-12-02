"""Forward observations use actual sealed synthetic M5 rows, not trading returns."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from mfx_research.p657_sim_forward_observations import SimForwardHorizon,read_sim_forward_path
from test_mfx_p607_sim_m5_source import m5_source,T


class SimForwardObservationTests(unittest.TestCase):
    def test_p657_forward_path_excludes_future_rows_until_horizon_and_retrieval_are_known(self):
        archive=m5_source(24)
        decision=T+timedelta(hours=1)
        horizon=SimForwardHorizon(6)
        pending=read_sim_forward_path(archive,decision,horizon,decision+timedelta(minutes=25))
        self.assertEqual((pending.status,pending.future),("PENDING_HORIZON",()))
        end=decision+timedelta(minutes=30)
        complete=read_sim_forward_path(archive,decision,horizon,end)
        self.assertEqual((complete.status,complete.baseline,complete.future),
                         ("COMPLETE",archive.bars[11],archive.bars[12:18]))
        row=archive.bars[17]
        late=replace(row,observation=replace(row.observation,retrieved_at_utc=end+timedelta(seconds=1)))
        delayed=replace(archive,bars=archive.bars[:17]+(late,)+archive.bars[18:])
        held=read_sim_forward_path(delayed,decision,horizon,end)
        self.assertEqual((held.status,held.future),("NOT_KNOWN_AT_EVALUATION",()))
        truncated=replace(archive,bars=archive.bars[:16])
        missing=read_sim_forward_path(truncated,decision,horizon,end)
        self.assertEqual((missing.status,missing.future),("INCOMPLETE_REFERENCE",()))
        with self.assertRaises(ValueError):
            read_sim_forward_path(archive,decision+timedelta(seconds=1),horizon,end)
        with self.assertRaises(ValueError):
            SimForwardHorizon(True)
