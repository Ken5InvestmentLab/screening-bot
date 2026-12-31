"""Offline fixtures for supplemental guard. Fictional milliseconds, no backend."""
import unittest
from dataclasses import replace

from weak_early_beta.new_a import release_early_recovery as gate


class RecoveryGateTest(unittest.TestCase):
    def setUp(self):
        self.base = 2_000_000
        self.hold = self.base + 800_000
        self.d = self.base + 725_000
        self.ds = (("hold",self.hold),("transition",self.d+2000),("grant",self.d+1000),
                   ("row",self.d+2000),("http",self.d))
        self.step=lambda k,w=10,r=20: gate.Step(k,w,r)
        self.inv=gate.Inventory("independent-fixture-only",tuple(k for k,_ in self.ds),
                        ("stage-cas",),"canonical",("forward","notification"),("provider","git","primary"))
        self.p=gate.Plan("original-case-and-scope",self.ds,
                         (self.step("stage-cas"),),self.step("canonical"),
                         (self.step("forward"),self.step("notification")),
                         (self.step("provider",130_000,30_000),self.step("git",100_000,10_000),
                          self.step("primary",100_000,10_000)),30_000,20_000,200,inventory=self.inv)
        self.j=gate.open_journal(self.p,self.c(0))

    def c(self,offset,wall=None,boot="test-boot"):
        return gate.Clock(boot,self.base+(offset if wall is None else wall),offset)

    def reserve(self,j,t,k,canon="OLD"):
        return gate.record_dispatch(self.p,j,self.c(t),canon,k,"op-"+k)

    def proof(self,j,t,after="OLD",**kw):
        i=j.pending
        return replace(gate.Receipt(self.p.scope,i.key,i.operation_id,"evidence-"+i.key,after,
                                    self.c(t),self.c(t+1)),**kw)

    def confirmed(self,j,t,k,after="OLD",before="OLD"):
        j=self.reserve(j,t,k,before)
        return gate.record_readback(self.p,j,self.c(t+2),self.proof(j,t+1,after))

    def selected(self):
        j=self.confirmed(self.j,1,"stage-cas")
        return self.confirmed(j,5,"canonical","NEW")

    def test_distinct_governing_deadline_and_unchanged_hold_watchdog(self):
        self.assertEqual(self.p.deadline,self.d)
        self.assertEqual(self.p.hard,self.hold-300_000)
        self.assertEqual(self.p.early,min(self.p.hard,self.d-380_000-30_000-20_000-200))
        self.assertLess(self.p.early,self.p.hard)

    def test_existing_earlier_watchdog_is_an_additional_stop(self):
        p=replace(self.p,prior_stops=(self.base+100,))
        self.assertEqual(p.stop,self.base+100)
        j=gate.open_journal(p,self.c(0))
        self.assertEqual(gate.choose(p,j,self.c(40),"OLD").kind,"LATCH_RESTORE")

    def test_unverified_or_incomplete_bound_rejected(self):
        for bad in (None,True,0,-1,3.5,"1"):
            with self.subTest(bad=bad),self.assertRaises(gate.Refused):
                self.step("x",bad,1)
        for kwargs in ({"lock_ms":False},{"jitter_ms":0},{"skew_ms":0},{"restore":()},
                       {"deadlines":self.ds[:-1]},{"deadlines":self.ds+self.ds[:1]},
                       {"forward":(self.p.select,)},{"prior_stops":(0,)}):
            with self.subTest(kwargs=kwargs),self.assertRaises(gate.Refused):
                replace(self.p,**kwargs)

    def test_unfit_forward_budget_blocks_first_external_cutover(self):
        p=replace(self.p,inventory=replace(self.inv,forward=("forward",)),forward=(self.step("forward",724_800,1),))
        with self.assertRaises(gate.Refused):
            gate.open_journal(p,self.c(0))

    def test_f_is_rechecked_at_actual_canonical_boundary_even_before_e(self):
        p=replace(self.p,inventory=replace(self.inv,forward=("forward",)),forward=(self.step("forward",724_600,20),))
        j=gate.open_journal(p,self.c(0))
        j=gate.record_dispatch(p,j,self.c(0),"OLD","stage-cas","op-stage-cas")
        j=gate.record_readback(p,j,self.c(2),self.proof(j,1))
        self.assertLess(self.base+200,p.early)
        self.assertEqual(gate.choose(p,j,self.c(200),"OLD").kind,"LATCH_RESTORE")
        with self.assertRaises(gate.Refused):
            gate.record_dispatch(p,j,self.c(200),"OLD","canonical","first-canonical")

    def test_reject_touching_forward_deadline(self):
        p=replace(self.p,inventory=replace(self.inv,forward=("forward",)),forward=(self.step("forward",724_720,20),))
        with self.assertRaises(gate.Refused):
            gate.open_journal(p,self.c(0))  # N30+sel30+F724740+S200 = 725000

    def test_real_phase_precedes_hard_watchdog_no_second_sender(self):
        e=self.p.early-self.base
        j=gate.latch_restore(self.p,self.j,self.c(e),"OLD")
        self.assertEqual(gate.choose(self.p,j,self.c(e),"OLD"),gate.Decision("DISPATCH","provider"))
        j=self.reserve(j,e,"provider")
        self.assertEqual(gate.choose(self.p,j,self.c(self.p.hard-self.base),"OLD").kind,"RECONCILE")
        with self.assertRaises(gate.Refused):
            self.reserve(j,self.p.hard-self.base,"provider")
        with self.assertRaises(gate.Refused):
            self.reserve(j,self.p.hard-self.base,"canonical")

    def test_durable_uncertain_selection_only_reconciled_even_if_canonical_old(self):
        j=self.reserve(self.confirmed(self.j,1,"stage-cas"),5,"canonical")
        j=gate.load_journal(self.p,gate.dump_journal(j))
        for canonical in ("OLD","NEW","UNKNOWN"):
            self.assertEqual(gate.choose(self.p,j,self.c(500000),canonical).kind,"RECONCILE")
        with self.assertRaises(gate.Refused):
            gate.latch_restore(self.p,j,self.c(500000),"OLD")
        with self.assertRaises(gate.Refused):
            gate.record_readback(self.p,j,self.c(10),self.proof(j,8,"OLD"))

    def test_known_new_never_restores_no_invented_phase(self):
        j=self.selected()
        self.assertEqual(gate.choose(self.p,j,self.c(20),"NEW"),gate.Decision("DISPATCH","forward"))
        self.assertEqual(gate.choose(self.p,j,self.c(20),"OLD").kind,"BLOCKED")
        with self.assertRaises(gate.Refused):
            gate.latch_restore(self.p,j,self.c(500000),"NEW")
        self.assertEqual(gate.choose(self.p,self.j,self.c(1),"NEW").kind,"BLOCKED")

    def test_stage_write_and_next_writer_require_fresh_canonical_and_scope(self):
        self.assertEqual(gate.choose(self.p,self.j,self.c(0),"UNKNOWN").kind,"BLOCKED")
        with self.assertRaises(gate.Refused):
            gate.choose(replace(self.p,scope="different"),self.j,self.c(0),"OLD")
        j=self.confirmed(self.j,1,"stage-cas")
        with self.assertRaises(gate.Refused):
            gate.record_dispatch(self.p,j,self.c(10),"OLD","canonical","op-stage-cas")

    def test_order_effect_read_and_operation_specific_receipt(self):
        j=self.reserve(self.j,10,"stage-cas")
        for kwargs in ({"operation_id":"other"},{"scope":"other"},{"effect":self.c(9)},
                       {"read":self.c(10)},{"key":"primary"},{"evidence_id":""}):
            with self.subTest(kwargs=kwargs),self.assertRaises(gate.Refused):
                gate.record_readback(self.p,j,self.c(20),self.proof(j,12,**kwargs))

    def test_original_inwindow_readback_may_be_imported_later_fresh_late_read_cannot(self):
        j=self.reserve(self.j,10,"stage-cas")
        late=self.d-self.base
        with self.assertRaises(gate.Refused):
            gate.record_readback(self.p,j,self.c(late+10),self.proof(j,late-1))
        j=gate.record_readback(self.p,j,self.c(late+10),self.proof(j,20))
        self.assertFalse(gate.terminal_only(self.p,j,self.c(late+20),"OLD"))

    def test_receipt_for_selected_branch_does_not_prove_future_steps(self):
        j=self.selected()
        self.assertFalse(gate.terminal_only(self.p,j,self.c(20),"NEW"))
        self.assertEqual(gate.choose(self.p,j,self.c(725000),"NEW").kind,"BLOCKED")

    def test_terminal_after_expiry_only_after_all_writes_and_reads_inside(self):
        j=self.confirmed(self.selected(),20,"forward","NEW","NEW")
        j=self.confirmed(j,30,"notification","NEW","NEW")
        self.assertTrue(gate.terminal_only(self.p,j,self.c(900000),"NEW"))
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"OLD"))
        x=gate.record_terminal(self.p,j,self.c(900000),"NEW","formal-terminal-id")
        self.assertEqual(x,gate.record_terminal(self.p,x,self.c(900001),"NEW","formal-terminal-id"))
        with self.assertRaises(gate.Refused):
            gate.record_terminal(self.p,x,self.c(900001),"NEW","other")
        self.assertEqual(gate.choose(self.p,x,self.c(900001),"NEW").kind,"CLOSED")

    def test_restore_terminal_requires_full_original_recovery_readback(self):
        t=self.p.early-self.base
        j=gate.latch_restore(self.p,self.j,self.c(t),"OLD")
        for key in ("provider","git","primary"):
            self.assertFalse(gate.terminal_only(self.p,j,self.c(t),"OLD"))
            j=self.confirmed(j,t,key)
            t+=4
        self.assertTrue(gate.terminal_only(self.p,j,self.c(900000),"OLD"))

    def test_rollback_forward_jump_restart_and_boot_change(self):
        j=gate.checkpoint_clock(self.p,self.j,self.c(10,wall=400000))
        j=gate.load_journal(self.p,gate.dump_journal(j))
        self.assertGreaterEqual(gate.observe_clock(j.clock,self.c(20,wall=5)).wall_ms,self.base+400010)
        self.assertNotEqual(gate.choose(self.p,j,self.c(20,wall=5),"OLD").kind,"DISPATCH")
        for c in (self.c(11,boot="fresh-boot"), self.c(9)):
            with self.assertRaises(gate.Refused):
                gate.choose(self.p,j,c,"OLD")

    def test_record_readback_after_clamped_deadline_forbidden(self):
        j=self.reserve(self.j,10,"stage-cas")
        j=gate.checkpoint_clock(self.p,j,self.c(11,wall=725000))
        with self.assertRaises(gate.Refused):
            gate.record_readback(self.p,j,self.c(20,wall=20),self.proof(j,15))

    def test_supplement_cannot_extend_lease_or_parse_alternate_journal(self):
        s=gate.dump_journal(self.j)
        for bad in (s+" ",s.replace('"phase":"NORMAL"','"phase":"NORMAL","phase":"NORMAL"'),
                    s.replace('"NORMAL"','"SELECTED"'),s.replace('"pending":null','"pending":false')):
            with self.subTest(bad=bad),self.assertRaises(gate.Refused):
                gate.load_journal(self.p,bad)
        with self.assertRaises(gate.Refused):
            gate.load_journal(replace(self.p,deadlines=self.ds[:-1]+(("http",self.d+5),)),s)

    def test_omitted_expiry_or_action_cannot_match_independent_inventory(self):
        for kw in ({"forward":self.p.forward[:-1]},{"restore":self.p.restore[:-1]},
                   {"restore":tuple(reversed(self.p.restore))},{"inventory":None},
                   {"inventory":replace(self.inv,deadlines=self.inv.deadlines+("auth2",))}):
            with self.subTest(kw=kw),self.assertRaises(gate.Refused):
                replace(self.p,**kw)

    def test_row_backstop_is_never_delayed_even_with_short_restore(self):
        p=replace(self.p,restore=tuple(self.step(s.key) for s in self.p.restore))
        self.assertEqual(p.early,p.hard)
        self.assertEqual(p.stop,dict(p.deadlines)["row"]-300000)
        self.assertLess(p.stop,p.hard)

    def test_veto_immediately_before_real_send_after_reservation(self):
        j=self.reserve(self.j,0,"stage-cas")
        self.assertTrue(gate.dispatch_still_timely(self.p,j,self.c(1),"OLD","stage-cas","op-stage-cas"))
        self.assertFalse(gate.dispatch_still_timely(self.p,j,self.c(1),"OLD","stage-cas","other"))
        self.assertFalse(gate.dispatch_still_timely(self.p,j,self.c(1),"UNKNOWN","stage-cas","op-stage-cas"))
        self.assertFalse(gate.dispatch_still_timely(self.p,j,self.c(500000),"OLD","stage-cas","op-stage-cas"))
        self.assertEqual(gate.choose(self.p,j,self.c(1),"OLD").kind,"RECONCILE")

    def test_normal_readback_overrun_is_faithful_irreversible_veto(self):
        j=self.reserve(self.j,1,"stage-cas")
        r=self.proof(j,2,read=self.c(302))
        j=gate.record_readback(self.p,j,self.c(303),r)
        self.assertEqual(j.receipts,(r,))
        self.assertEqual(j.receipt_dispatches[0].clock,self.c(1))
        self.assertEqual(j.breach_keys,("stage-cas",))
        j=gate.load_journal(self.p,gate.dump_journal(j))
        self.assertEqual(gate.choose(self.p,j,self.c(304),"OLD").kind,"LATCH_RESTORE")
        with self.assertRaises(gate.Refused):
            self.reserve(j,304,"canonical")
        with self.assertRaises(gate.Refused):
            gate.dump_journal(replace(j,breach_keys=()))
        j=gate.latch_restore(self.p,j,self.c(304),"OLD")
        self.assertEqual(gate.choose(self.p,j,self.c(305),"OLD"),gate.Decision("DISPATCH","provider"))

    def test_normal_effect_overrun_veto_even_if_readback_fast(self):
        j=self.reserve(self.j,1,"stage-cas")
        j=gate.record_readback(self.p,j,self.c(14),self.proof(j,12))
        self.assertEqual(j.breach_keys,("stage-cas",))
        self.assertEqual(gate.choose(self.p,j,self.c(15),"OLD").kind,"LATCH_RESTORE")

    def test_exact_component_upper_bounds_are_not_overrun(self):
        j=self.reserve(self.j,1,"stage-cas")
        j=gate.record_readback(self.p,j,self.c(31),self.proof(j,11,read=self.c(31)))
        self.assertEqual(j.breach_keys,())
        self.assertEqual(gate.choose(self.p,j,self.c(32),"OLD"),gate.Decision("DISPATCH","canonical"))

    def test_overrun_with_no_remaining_recovery_window_never_dispatches(self):
        j=self.reserve(self.j,1,"stage-cas")
        j=gate.record_readback(self.p,j,self.c(500001),self.proof(j,2,read=self.c(500000)))
        for canonical in ("OLD","NEW","UNKNOWN"):
            self.assertEqual(gate.choose(self.p,j,self.c(500002),canonical).kind,"BLOCKED")
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"OLD"))

    def test_proven_actual_first_canonical_overrun_cannot_flip_or_resend(self):
        j=self.reserve(self.confirmed(self.j,1,"stage-cas"),5,"canonical")
        j=gate.record_readback(self.p,j,self.c(20),self.proof(j,17,"NEW"))
        self.assertEqual(j.phase,"SELECTED")
        self.assertEqual(j.breach_keys,("canonical",))
        self.assertEqual(gate.choose(self.p,j,self.c(21),"NEW").kind,"BLOCKED")
        self.assertEqual(gate.choose(self.p,j,self.c(21),"OLD").kind,"BLOCKED")
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"NEW"))

    def test_inwindow_final_receipt_overrun_does_not_hide_facts(self):
        j=self.confirmed(self.selected(),20,"forward","NEW","NEW")
        j=self.reserve(j,30,"notification","NEW")
        j=gate.record_readback(self.p,j,self.c(70),self.proof(j,31,"NEW",read=self.c(69)))
        self.assertEqual(j.breach_keys,("notification",))
        self.assertTrue(gate.terminal_only(self.p,j,self.c(900000),"NEW"))
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"OLD"))

    def test_restore_own_bound_overrun_blocks_subsequent_recovery_effect(self):
        t=self.p.early-self.base
        j=self.reserve(gate.latch_restore(self.p,self.j,self.c(t),"OLD"),t,"provider")
        effect=t+130001
        j=gate.record_readback(self.p,j,self.c(effect+2),self.proof(j,effect))
        self.assertEqual(j.breach_keys,("provider",))
        self.assertEqual(gate.choose(self.p,j,self.c(effect+3),"OLD").kind,"BLOCKED")

    def test_clock_highwater_overrun_not_erased_by_wall_rollback(self):
        j=self.reserve(self.j,1,"stage-cas")
        j=gate.checkpoint_clock(self.p,j,self.c(2,wall=310))
        j=gate.record_readback(self.p,j,self.c(4,wall=4),self.proof(j,2))
        self.assertEqual(j.receipts[0].effect.wall_ms,self.base+310)
        self.assertEqual(j.breach_keys,("stage-cas",))
        self.assertEqual(gate.choose(self.p,j,self.c(5),"OLD").kind,"LATCH_RESTORE")

    def proof_not_sent(self,j,t,canonical="OLD",**kw):
        q=j.pending
        return replace(gate.NotSent(self.p.scope,q.key,q.operation_id,"cancel-"+q.key,
                                    canonical,self.c(t)),**kw)

    def cancel(self,j,t,canonical="OLD"):
        receipt=self.proof_not_sent(j,t,canonical)
        # Mock authoritative host proof retirement: test only.
        return gate.record_not_sent(self.p,j,self.c(t+1),receipt,
                                    authenticate_live_unconsumed=lambda q,p:True)

    def test_cancel_proven_no_send_original_canonical_only_restore(self):
        j=self.reserve(self.confirmed(self.j,1,"stage-cas"),5,"canonical")
        self.assertFalse(gate.dispatch_still_timely(self.p,j,self.c(15),"OLD","canonical","op-canonical"))
        j=self.cancel(j,15)
        self.assertIsNone(j.pending)
        self.assertEqual(j.not_sent[0].intent.key,"canonical")
        self.assertEqual(j.not_sent[0].proof.observed,self.c(15))
        j=gate.load_journal(self.p,gate.dump_journal(j))
        self.assertEqual(gate.choose(self.p,j,self.c(17),"OLD").kind,"LATCH_RESTORE")
        with self.assertRaises(gate.Refused):
            self.reserve(j,17,"canonical")
        j=gate.latch_restore(self.p,j,self.c(17),"OLD")
        for t,key in ((18,"provider"),(22,"git"),(26,"primary")):
            j=self.confirmed(j,t,key)
        self.assertTrue(gate.terminal_only(self.p,j,self.c(900000),"OLD"))

    def test_cancel_selected_or_restoring_stops_incomplete_branch(self):
        j=self.cancel(self.reserve(self.selected(),20,"forward","NEW"),31,"NEW")
        self.assertEqual(gate.choose(self.p,j,self.c(33),"NEW").kind,"BLOCKED")
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"NEW"))
        t=self.p.early-self.base
        j=gate.latch_restore(self.p,self.j,self.c(t),"OLD")
        j=self.cancel(self.reserve(j,t,"provider"),t+1)
        self.assertEqual(gate.choose(self.p,j,self.c(t+3),"OLD").kind,"BLOCKED")
        self.assertFalse(gate.terminal_only(self.p,j,self.c(900000),"OLD"))

    def test_no_send_proof_cannot_be_inferred_from_existing_pending_or_stale_state(self):
        j=self.reserve(self.j,1,"stage-cas")
        self.assertEqual(gate.choose(self.p,j,self.c(200),"OLD").kind,"RECONCILE")
        r=self.proof_not_sent(j,300)
        for auth in (None,lambda q,p:False,lambda q,p:1):
            with self.assertRaises(gate.Refused):
                gate.record_not_sent(self.p,j,self.c(301),r,authenticate_live_unconsumed=auth)
        for kw in ({"scope":"another"},{"operation_id":"another"},{"canonical_before":"NEW"},
                   {"observed":self.c(0)},{"key":"provider"}):
            with self.assertRaises(gate.Refused):
                gate.record_not_sent(self.p,j,self.c(301),replace(r,**kw),
                                      authenticate_live_unconsumed=lambda q,p:True)
        x=self.cancel(j,300)
        with self.assertRaises(gate.Refused):
            gate.record_not_sent(self.p,x,self.c(301),r,authenticate_live_unconsumed=lambda q,p:True)

    def test_abandoned_normal_then_abandoned_restore_distinct_immutable_ids(self):
        a=self.cancel(self.reserve(self.j,1,"stage-cas"),11)
        a=gate.latch_restore(self.p,a,self.c(13),"OLD")
        a=self.cancel(self.reserve(a,13,"provider"),14)
        self.assertEqual(len(a.not_sent),2)
        self.assertEqual(gate.load_journal(self.p,gate.dump_journal(a)),a)
        for bad in (replace(a,not_sent=a.not_sent[::-1]),replace(a,not_sent=a.not_sent+a.not_sent[:1])):
            with self.assertRaises(gate.Refused):
                gate.dump_journal(bad)

    def test_replay_and_nonprefix_closed_history_rejected(self):
        j=self.confirmed(self.selected(),20,"forward","NEW","NEW")
        for x in (replace(j,receipts=j.receipts[1:]),replace(j,phase="CLOSED",terminal_id="x"),
                  replace(j,receipts=j.receipts+(j.receipts[-1],))):
            with self.assertRaises(gate.Refused):
                gate.dump_journal(x)


if __name__ == "__main__":
    unittest.main()
