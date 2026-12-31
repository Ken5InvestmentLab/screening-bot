"""Pure additional veto for a *new* release; never issues or renews authority.

Trusted host: bind this plan to the original scope, verify actual primary state,
acquire the existing OS exclusion, compare-and-swap durable journal records,
persist clock high-water and independently authenticate all receipts.
No OS/network/clock/credential calls and no dispatch/terminal side effects.
"""
import json
from dataclasses import asdict, dataclass, replace


class Refused(ValueError):
    pass


def _must(ok, message):
    if not ok:
        raise Refused(message)


def _number(n, name, zero=False):
    _must(type(n) is int and n >= (0 if zero else 1), name)


def _name(s, name):
    _must(type(s) is str and bool(s.strip()), name)


@dataclass(frozen=True)
class Step:
    key: str
    write_ms: int
    read_ms: int

    def __post_init__(self):
        _name(self.key, "unbound step")
        _number(self.write_ms, "missing hard write/overhead bound")
        _number(self.read_ms, "missing independent readback bound")

    @property
    def cost(self):
        return self.write_ms + self.read_ms


def _cost(steps):
    return sum(s.cost for s in steps)


@dataclass(frozen=True)
class Inventory:
    """Independent pinned audit of every real boundary; not generated from estimates."""
    reference: str
    deadlines: tuple
    normal: tuple
    select: str
    forward: tuple
    restore: tuple

    def __post_init__(self):
        _name(self.reference, "independent inventory pin required")
        _name(self.select, "missing canonical decision")
        for xs in (self.deadlines,self.normal,self.forward,self.restore):
            _must(type(xs) is tuple and xs, "missing reviewed inventory branch")
            for k in xs:
                _name(k, "unnamed inventory entry")
            _must(len(xs) == len(set(xs)), "ambiguous reviewed inventory")


@dataclass(frozen=True)
class Plan:
    scope: str
    deadlines: tuple   # (role, actual original absolute expiry, ms)
    normal: tuple      # all preselection external steps in dependency order
    select: Step       # first canonical transition, with independent readback
    forward: tuple     # all postselection steps through last substantive readback
    restore: tuple     # all predecessor steps through last substantive readback
    lock_ms: int       # L, worst residual critical section, including ambiguity
    jitter_ms: int     # J, hard wake/scheduling latency
    skew_ms: int       # S, positive slack
    inventory: Inventory   # independently pinned, not inferred from these Step objects
    prior_stops: tuple = ()  # *additional* pre-existing normal stop instants

    def __post_init__(self):
        _name(self.scope, "original scope identity required")
        _must(type(self.deadlines) is tuple and all(type(x) is tuple and len(x) == 2
              for x in self.deadlines), "incomplete governing deadline table")
        for k, v in self.deadlines:
            _name(k, "unbound deadline")
            _number(v, "unverified deadline")
        keys = [k for k, _ in self.deadlines]
        _must({"hold","transition","grant","row","http"} <= set(keys)
              and len(keys) == len(set(keys)), "missing/duplicate governing role")
        for xs in (self.normal, self.forward, self.restore):
            _must(type(xs) is tuple and xs and all(type(s) is Step for s in xs),
                  "missing, unbounded, or unordered branch")
        _must(type(self.select) is Step, "unbounded canonical action")
        steps = self.normal + (self.select,) + self.forward + self.restore
        ids = {s.key for s in steps}
        _must(len(ids) == len(steps), "step keys must be distinct across branches")
        inv = self.inventory
        _must(type(inv) is Inventory and set(keys) == set(inv.deadlines)
              and tuple(s.key for s in self.normal) == inv.normal and self.select.key == inv.select
              and tuple(s.key for s in self.forward) == inv.forward
              and tuple(s.key for s in self.restore) == inv.restore,
              "timing coverage differs from exact independent inventory")
        _must(type(self.prior_stops) is tuple, "unreviewed stop table")
        for v in self.prior_stops:
            _number(v, "unverified existing veto")
        for v in (self.lock_ms, self.jitter_ms, self.skew_ms):
            _number(v, "missing hard safety bound")
        _must(0 < self.stop <= self.early <= self.hard, "no positive timing window")

    @property
    def deadline(self):
        return min(v for _, v in self.deadlines)

    @property
    def hard(self):
        return dict(self.deadlines)["hold"] - 300_000

    @property
    def early(self):
        return min(self.hard, self.deadline - _cost(self.restore) - self.lock_ms
                   - self.jitter_ms - self.skew_ms)

    @property
    def stop(self):
        # 511f prepare() also arms this *separate existing* transition-row watchdog.
        row_stop = dict(self.deadlines)["row"] - 300_000
        return min((self.early, row_stop) + self.prior_stops)


@dataclass(frozen=True)
class Clock:
    boot: str
    wall_ms: int  # persisted effective epoch high-water, or freshly sampled epoch
    mono_ms: int  # same-boot monotonic clock including suspend time

    def __post_init__(self):
        _name(self.boot, "missing authenticated boot identity")
        _number(self.wall_ms, "invalid epoch")
        _number(self.mono_ms, "invalid monotonic sample", zero=True)


def observe_clock(mark, sample):
    _must(type(mark) is Clock and type(sample) is Clock
          and mark.boot == sample.boot and sample.mono_ms >= mark.mono_ms,
          "clock discontinuity; no new dispatch")
    projected = mark.wall_ms + sample.mono_ms - mark.mono_ms
    return Clock(mark.boot, max(projected, sample.wall_ms), sample.mono_ms)


@dataclass(frozen=True)
class Intent:
    key: str
    operation_id: str  # unique bound to actual original before/after/request
    clock: Clock


@dataclass(frozen=True)
class Receipt:
    scope: str
    key: str
    operation_id: str
    evidence_id: str  # authenticated operation-specific immutable receipt reference
    canonical_after: str  # OLD/NEW from an independent original readback
    effect: Clock
    read: Clock


@dataclass(frozen=True)
class NotSent:
    """Only authenticated original live pre-call cancellation; never an inference."""
    scope: str
    key: str
    operation_id: str
    evidence_id: str
    canonical_before: str
    observed: Clock


@dataclass(frozen=True)
class Abandoned:
    intent: Intent
    proof: NotSent


@dataclass(frozen=True)
class Journal:
    plan: Plan
    clock: Clock
    phase: str = "NORMAL"
    pending: object = None
    receipts: tuple = ()
    terminal_id: str = ""
    receipt_dispatches: tuple = ()  # parallel original immutable intents
    breach_keys: tuple = ()  # derived, never reset
    not_sent: tuple = ()  # immutable original pre-send no-effect evidence


@dataclass(frozen=True)
class Decision:
    kind: str
    key: str = ""


def open_journal(plan, clock):
    """Original new-case creation only; restart MUST load existing CAS record."""
    _must(type(plan) is Plan and type(clock) is Clock, "unbound opening")
    j = Journal(plan, clock)
    _must(choose(plan, j, clock, "OLD").kind == "DISPATCH", "no safe cutover")
    return j


def _next(xs, done):
    return tuple(s for s in xs if s.key not in done)


def _ok_forward(p, at, todo):
    return at + _cost(todo) + p.skew_ms < p.deadline


def _bound_exceeded(step, intent, receipt):
    # Effective wall time advances at least as fast as same-boot elapsed time.
    # A forward wall jump may conservatively stop the operation sooner.
    return (receipt.effect.wall_ms - intent.clock.wall_ms > step.write_ms or
            receipt.read.wall_ms - receipt.effect.wall_ms > step.read_ms)


def _intent_checked(q, *, boot, key, operation_id):
    _must(type(q) is Intent and q.key == key and q.operation_id == operation_id
          and type(q.clock) is Clock and q.clock.boot == boot, "unbound original dispatch")
    _name(q.operation_id, "missing operation identity")


def _after(a,b):
    _must(observe_clock(a,b) == b,"nonmonotonic effective time")


def _structure(p, j):
    _must(type(p) is Plan and type(j) is Journal and j.plan == p, "plan mismatch")
    _must(j.phase in {"NORMAL", "RESTORING", "SELECTED", "CLOSED"}
          and all(type(x) is tuple for x in (j.receipts,j.receipt_dispatches,j.breach_keys,j.not_sent))
          and len(j.receipts) == len(j.receipt_dispatches) and type(j.clock) is Clock,
          "journal schema invalid")
    # Never accept reordered, cross-plan, duplicate, branch-mixed or non-prefix
    # history. Host provides authenticated CAS lineage; this is not a signature.
    normale = [s.key for s in p.normal]
    fwd = [s.key for s in p.forward]
    rst = [s.key for s in p.restore]
    step_by_key={s.key:s for s in p.normal+(p.select,)+p.forward+p.restore}
    keys, ids, refs, breaches = [], set(), set(), []
    for q,r in zip(j.receipt_dispatches,j.receipts):
        _must(type(r) is Receipt and r.scope == p.scope, "receipt scope")
        _must(r.key in step_by_key, "unplanned receipt")
        _intent_checked(q,boot=j.clock.boot,key=r.key,operation_id=r.operation_id)
        _name(r.evidence_id, "missing immutable receipt")
        _must(r.key not in keys and r.operation_id not in ids and r.evidence_id not in refs,
              "receipt replay")
        _must(r.canonical_after == ("NEW" if r.key in [p.select.key] + fwd else "OLD"),
              "receipt branch mismatch")
        _must(type(r.effect) is Clock and type(r.read) is Clock and
              r.effect.boot == r.read.boot == j.clock.boot and
              r.effect.mono_ms <= r.read.mono_ms <= j.clock.mono_ms and
              r.effect.wall_ms <= r.read.wall_ms <= j.clock.wall_ms and
              r.read.wall_ms < p.deadline, "unproven receipt chronology")
        _after(q.clock,r.effect)
        _after(r.effect,r.read)
        _after(r.read,j.clock)
        if keys:
            last = j.receipts[len(keys)-1].read
            _after(last,q.clock)
        if _bound_exceeded(step_by_key[r.key],q,r):
            breaches.append(r.key)
        keys.append(r.key); ids.add(r.operation_id); refs.add(r.evidence_id)
    _must(tuple(breaches) == j.breach_keys, "hard-bound overrun history lost or altered")
    normal_prefix = [k for k in keys if k in normale]
    pre = normale[:len(normal_prefix)]
    _must(pre == normal_prefix, "skipped preselection step")
    rest = keys[len(pre):]
    selected = p.select.key in keys
    if selected:
        _must(pre == normale and keys == pre + [p.select.key] + fwd[:len(rest)-1]
              and j.phase in {"SELECTED","CLOSED"}, "invalid forward history")
    else:
        _must(keys == pre + rst[:len(rest)] and j.phase != "SELECTED"
              and (not rest or j.phase in {"RESTORING","CLOSED"}), "invalid restore history")
    # No successful later dispatch in a branch after its hard-bound proof failed.
    # Only preselection -> separately reviewed restoration is ever allowed.
    for index,key in enumerate(keys):
        if key in breaches:
            later=keys[index+1:]
            _must(not later or (key in normale and all(k in rst for k in later)),
                  "hard-bound breach followed by illegal mutation")
    abandoned_normal=None
    abandoned_branch=None
    for x in j.not_sent:
        _must(type(x) is Abandoned and type(x.proof) is NotSent,
              "invalid no-send record")
        q,r=x.intent,x.proof
        _must(r.scope == p.scope and r.key in step_by_key and r.key not in keys,
              "no-send scope/step mismatch")
        _intent_checked(q,boot=j.clock.boot,key=r.key,operation_id=r.operation_id)
        _name(r.evidence_id, "missing immutable no-send proof")
        _must(q.operation_id not in ids and r.evidence_id not in refs,
              "no-send proof replay")
        _must(type(r.observed) is Clock and q.clock.wall_ms < p.deadline,
              "no-send evidence is unbound")
        _after(q.clock,r.observed); _after(r.observed,j.clock)
        is_pre=r.key in normale+[p.select.key]
        _must(r.canonical_before == ("NEW" if r.key in fwd else "OLD"),
              "no-send canonical mismatch")
        if is_pre:
            expected=(normale+[p.select.key])[len(pre)]
            _must(not selected and abandoned_normal is None and abandoned_branch is None
                  and expected == r.key,"unexpected/repeated normal cancellation")
            if pre:
                _after(j.receipts[len(pre)-1].read,q.clock)
            if rest:
                _after(r.observed,j.receipt_dispatches[len(pre)].clock)
            _must(not any(k in breaches for k in pre),"normal dispatch after prior overrun")
            abandoned_normal=x
        else:
            prefix=(fwd[len(rest)-1:] if selected else rst[len(rest):])
            _must(j.phase in {"SELECTED","RESTORING"} and abandoned_branch is None
                  and prefix and prefix[0] == r.key,"unexpected/repeated branch cancellation")
            if keys:
                _after(j.receipts[-1].read,q.clock)
            if abandoned_normal is not None:
                _after(abandoned_normal.proof.observed,q.clock)
            _must(not any(k in breaches for k in rest),
                  "dispatch after same branch overrun")
            abandoned_branch=x
        refs.add(r.evidence_id);ids.add(r.operation_id)
    if j.phase == "CLOSED":
        _must(j.pending is None and (rest == [p.select.key] + fwd if selected else rest == rst),
              "closed without complete branch")
        _must(abandoned_branch is None,"closed after incomplete branch cancellation")
        _name(j.terminal_id, "missing terminal original")
    else:
        _must(j.terminal_id == "", "early terminal identity")
    if j.pending is not None:
        q = j.pending
        possible = ((normale + [p.select.key])[len(pre):] if j.phase == "NORMAL" else
                    fwd[len(rest)-1:] if j.phase == "SELECTED" else rst[len(rest):])
        _must(type(q) is Intent and bool(possible) and q.key == possible[0]
              and q.key not in keys and q.operation_id not in ids, "unexpected pending dispatch")
        _name(q.operation_id, "missing operation identity")
        _must(abandoned_branch is None and (j.phase != "NORMAL" or
              (abandoned_normal is None and not breaches)) and
              (j.phase == "NORMAL" or not any(k in breaches for k in rest)),
              "pending dispatch after durable veto")
        _must(type(q.clock) is Clock and q.clock.boot == j.clock.boot and
              q.clock.mono_ms <= j.clock.mono_ms and q.clock.wall_ms <= j.clock.wall_ms and
              q.clock.wall_ms < p.deadline and (not keys or
              (q.clock.mono_ms >= j.receipts[-1].read.mono_ms and
               q.clock.wall_ms >= j.receipts[-1].read.wall_ms)), "unbound dispatch clock")
        _after(q.clock,j.clock)
        if keys:
            _after(j.receipts[-1].read,q.clock)
        if abandoned_normal is not None:
            _after(abandoned_normal.proof.observed,q.clock)
    return set(keys)


def choose(plan, journal, sample, canonical):
    """Canonical is the just-read exact bound canonical state under shared lock."""
    p, j = plan, journal
    done = _structure(p, j)
    now = observe_clock(j.clock, sample).wall_ms
    if j.phase == "CLOSED":
        return Decision("CLOSED")
    if j.pending is not None:
        return Decision("RECONCILE", j.pending.key)  # no mutation / no redelivery
    expected = "NEW" if j.phase == "SELECTED" else "OLD"
    if canonical != expected:
        return Decision("BLOCKED", "canonical-unproved")
    if j.phase in {"SELECTED","RESTORING"}:
        remaining = _next(p.forward if j.phase == "SELECTED" else p.restore, done)
        if not remaining:
            return Decision("TERMINAL_ONLY")
        if any(k in j.breach_keys for k in
               ([p.select.key]+[s.key for s in p.forward] if j.phase == "SELECTED" else
                [s.key for s in p.restore])) or any(x.proof.key not in
                [s.key for s in p.normal]+[p.select.key] for x in j.not_sent):
            return Decision("BLOCKED", "discredited-branch-bounds-or-cancelled")
        if not _ok_forward(p, now, remaining):
            return Decision("BLOCKED","insufficient-branch-budget")
        return Decision("DISPATCH", remaining[0].key)
    pre = _next(p.normal, done)
    to_select = pre + (p.select,)
    if (j.breach_keys or j.not_sent or now + _cost(to_select) >= p.stop or
            not _ok_forward(p, now, to_select + p.forward)):
        # If already too late for a safe normal branch, allow conservative early
        # restoration only via explicitly approved host route, never a new grant.
        if _ok_forward(p, now, p.restore):
            return Decision("LATCH_RESTORE")
        return Decision("BLOCKED", "insufficient-restore-budget")
    return Decision("DISPATCH", to_select[0].key)


def latch_restore(plan, journal, sample, canonical):
    _must(choose(plan, journal, sample, canonical).kind == "LATCH_RESTORE",
          "restore may not start")
    return replace(journal, phase="RESTORING", clock=observe_clock(journal.clock, sample))


def record_dispatch(plan, journal, sample, canonical, key, operation_id):
    _must(choose(plan, journal, sample, canonical) == Decision("DISPATCH",key),
          "first dispatch denied; read old result only")
    _name(operation_id, "empty operation locator")
    _must(all(r.operation_id != operation_id for r in journal.receipts) and
          all(x.proof.operation_id != operation_id for x in journal.not_sent), "replayed operation")
    mark = observe_clock(journal.clock, sample)
    return replace(journal, clock=mark, pending=Intent(key, operation_id, mark))


def record_readback(plan, journal, sample, receipt):
    """Never sends. A late import is allowed ONLY for authentic in-window reads."""
    _structure(plan, journal)
    q = journal.pending
    _must(q is not None and type(receipt) is Receipt and
          (receipt.scope, receipt.key, receipt.operation_id) == (plan.scope, q.key, q.operation_id),
          "no matching original dispatch")
    _name(receipt.evidence_id, "missing immutable primary readback")
    _must(all(r.evidence_id != receipt.evidence_id for r in journal.receipts) and
          all(x.proof.evidence_id != receipt.evidence_id for x in journal.not_sent), "reused evidence")
    _must(type(receipt.effect) is Clock and type(receipt.read) is Clock,
          "missing effective clock snapshots at effect/read")
    effect_anchor = (journal.clock if journal.clock.mono_ms <= receipt.effect.mono_ms else q.clock)
    effect = observe_clock(effect_anchor, receipt.effect)
    observed = observe_clock(effect, receipt.read)
    if journal.clock.mono_ms <= receipt.read.mono_ms:
        extra = observe_clock(journal.clock, receipt.read)
        observed = Clock(observed.boot,max(observed.wall_ms,extra.wall_ms),observed.mono_ms)
    final_anchor = observe_clock(observed, sample)
    current = observe_clock(journal.clock, sample)
    now = Clock(current.boot,max(current.wall_ms,final_anchor.wall_ms),current.mono_ms)
    _must(observed.mono_ms <= now.mono_ms and observed.wall_ms <= now.wall_ms
          and observed.wall_ms < plan.deadline, "effect and independent read not proven in-window")
    sel = q.key == plan.select.key
    expected = "NEW" if sel or journal.phase == "SELECTED" else "OLD"
    _must(receipt.canonical_after == expected, "canonical does not prove chosen branch")
    # Snapshots in genuine host receipt must bind independent provider/Git/D1/
    # notification identities, not merely the desired state or local timestamps.
    r = replace(receipt, effect=effect, read=observed)
    step=next(s for s in plan.normal+(plan.select,)+plan.forward+plan.restore if s.key==q.key)
    breaches=(q.key,) if _bound_exceeded(step,q,r) else ()
    out = replace(journal, phase="SELECTED" if sel else journal.phase,
                  clock=now, pending=None, receipts=journal.receipts + (r,),
                  receipt_dispatches=journal.receipt_dispatches + (q,),
                  breach_keys=journal.breach_keys + breaches)
    _structure(plan, out)
    return out


def record_not_sent(plan, journal, sample, proof, *, authenticate_live_unconsumed):
    """Import only an authenticated immutable pre-call no-effect record.

    Trusted host must prove same live original owner under original lock, its
    original one-use send right still unconsumed, and no primitive invocation.
    Cannot be inferred from an exception, a timeout, OLD, restart, or a desired
    state. No new send permission follows from this method, even before D.
    A subsequent original restoration must pass its own independent admission.
    """
    _structure(plan,journal)
    q=journal.pending
    _must(q is not None and type(proof) is NotSent and
          (proof.scope,proof.key,proof.operation_id)==(plan.scope,q.key,q.operation_id),
          "no matching original reservation")
    _name(proof.evidence_id,"missing authenticated not-sent evidence")
    _must(all(r.evidence_id!=proof.evidence_id for r in journal.receipts) and
          all(x.proof.evidence_id!=proof.evidence_id for x in journal.not_sent),
          "reused evidence")
    expected="NEW" if journal.phase=="SELECTED" else "OLD"
    _must(proof.canonical_before==expected and type(proof.observed) is Clock and
          proof.observed.mono_ms >= journal.clock.mono_ms,
          "pre-send cancellation cannot be imported from stale dispatch")
    observed=observe_clock(journal.clock,proof.observed)
    now=observe_clock(observed,sample)
    _must(callable(authenticate_live_unconsumed) and
          authenticate_live_unconsumed(q,proof) is True,
          "no authenticated original live unconsumed send authority")
    out=replace(journal,clock=now,pending=None,
                not_sent=journal.not_sent+(Abandoned(q,replace(proof,observed=observed)),))
    _structure(plan,out)
    return out


def terminal_only(plan, journal, sample, canonical):
    """Eligibility only. Never mints or unlocks the ordinary terminal."""
    return choose(plan, journal, sample, canonical).kind == "TERMINAL_ONLY"


def record_terminal(plan, journal, sample, canonical, terminal_id):
    """Record an independently verified pre-existing formal terminal/lock release."""
    _name(terminal_id, "missing original terminal")
    if choose(plan,journal,sample,canonical).kind == "CLOSED":
        _must(terminal_id == journal.terminal_id, "conflicting duplicate terminal")
        return journal
    _must(terminal_only(plan, journal, sample, canonical), "substantive steps incomplete")
    return replace(journal, clock=observe_clock(journal.clock, sample),
                   phase="CLOSED", terminal_id=terminal_id)

def checkpoint_clock(plan, journal, sample):
    """Persist each such mark by CAS, including veto/no-work decisions."""
    _structure(plan, journal)
    return replace(journal, clock=observe_clock(journal.clock,sample))


def make_plan(*args, **kwargs):
    """Named constructor; all bounds in integer milliseconds."""
    return Plan(*args, **kwargs)


def _canonical(obj):
    return json.dumps(obj, ensure_ascii=True, allow_nan=False, sort_keys=True,
                      separators=(",",":"))


def dump_journal(j):
    _structure(j.plan, j)
    return _canonical({"schema":"NEW_A_EARLY_RECOVERY_SUPPLEMENT_V2","journal":asdict(j)})


def _strict_object(pairs):
    o = {}
    for k,v in pairs:
        _must(k not in o,"duplicate JSON member")
        o[k]=v
    return o


def load_journal(authenticated_plan, data):
    """Exact canonical bytes plus an externally authenticated, CAS-pinned journal."""
    _must(type(data) is str and type(authenticated_plan) is Plan, "unbound document")
    try:
        v = json.loads(data,object_pairs_hook=_strict_object)
        _must(type(v) is dict and set(v) == {"schema","journal"}
              and v["schema"] == "NEW_A_EARLY_RECOVERY_SUPPLEMENT_V2","bad schema")
        j = v["journal"]
        _must(type(j) is dict and set(j) == {"plan","clock","phase","pending","receipts","terminal_id",
                        "receipt_dispatches","breach_keys","not_sent"}
              and _canonical(j["plan"]) == _canonical(asdict(authenticated_plan)),"plan changed")
        _must(type(j["receipts"]) is list, "bad receipt list")
        rs = []
        for r in j["receipts"]:
            rs.append(Receipt(**dict(r,effect=Clock(**r["effect"]),read=Clock(**r["read"]))))
        def intent(q):
            return Intent(**dict(q,clock=Clock(**q["clock"])))
        _must(all(type(j[k]) is list for k in ("receipt_dispatches","breach_keys","not_sent")),
              "bad timing/abandonment list")
        abandons=[]
        for x in j["not_sent"]:
            _must(type(x) is dict and set(x)=={"intent","proof"},"bad no-send entry")
            p=x["proof"]
            abandons.append(Abandoned(intent(x["intent"]),NotSent(**dict(p,observed=Clock(**p["observed"])))))
        q=j["pending"]
        out=Journal(authenticated_plan,Clock(**j["clock"]),j["phase"],
                    None if q is None else intent(q),tuple(rs),j["terminal_id"],
                    tuple(intent(q) for q in j["receipt_dispatches"]),tuple(j["breach_keys"]),
                    tuple(abandons))
        _must(dump_journal(out) == data,"unknown/missing fields or noncanonical document")
        return out
    except (TypeError,KeyError,AttributeError,ValueError) as ex:
        raise Refused("invalid or inconsistent journal") from ex

def dispatch_still_timely(plan, journal, sample, canonical, key, operation_id):
    """Last negative gate immediately before external call; NOT a send capability.

    Also veto once the dispatch-to-effect bound has already been spent. The
    host must bound actual invocation completion within the *remaining* span,
    not restart the timeout at invocation. Remote timeout proves no such bound.
    Only the original still-live stack that just won and fsynced the exclusive
    reservation may call the primitive once. On restart/timeout, reconcile only.
    An approval, persisted intent, or True here does not authorize replay.
    """
    _structure(plan,journal)
    q=journal.pending
    if q is None or (q.key,q.operation_id) != (key,operation_id):
        return False
    now=observe_clock(journal.clock,sample).wall_ms
    step=next(s for s in plan.normal+(plan.select,)+plan.forward+plan.restore if s.key==key)
    if now-q.clock.wall_ms >= step.write_ms:
        return False
    base=replace(journal,pending=None)
    return choose(plan,base,sample,canonical) == Decision("DISPATCH",key)
