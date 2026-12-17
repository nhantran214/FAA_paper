-- Platform rules at the database tier (spec 5.4). Generic: no trigger names a process.
--
-- Runs after the DDL, inside schema core. The rules read the session values that
-- tonomyx.core.db.acting_as sets with SET LOCAL:
--   tonomyx.actor               the acting role code
--   tonomyx.actor_kind          coordinator | digital | human | external
--   tonomyx.governance_version  the governance version that allowed the action
--
-- An action always runs under acting_as. A write with no actor kind set is the
-- platform loading given data (master rows, a case's starting state, released
-- money values), not an action: rules 1-5 and the approver gate bind actors only
-- and stand aside for it. The engine relies on this to load a case (ruling R2a).
-- Rule 6 always holds: the event log is append-only, and an event row needs a
-- session actor and governance version.
--
-- Trust boundary (ruling R2h). This tier trusts the tonomyx.* session settings.
-- Only the platform's tool layer sets them, through acting_as; an actor (digital
-- employee, person, outside party) never gets a raw connection, so it cannot set
-- them itself, nor disable a trigger. The connection runs as the schema owner,
-- which can do both; a separate non-owner database role for acting connections
-- is later hardening (sub-project C).
--
-- Left to the tool tier: the business gate routes every new approval (Task 5/6),
-- so an actor inserting a pending approval routed to itself is the tool tier's to
-- refuse. Here an approval is never inserted already decided, never deleted, and
-- decided only by its routed approver, so such a row can only add to a chain.
--
-- Not enforced here (ruling R2d): the derived amounts (document_line.line_amount,
-- document.vat_amount and total_amount, approval.amount, payment.amount). The
-- tool tier computes them itself and ignores any value a caller passes (P4).
--
-- Every refusal raises SQLSTATE 42501 (insufficient_privilege) with a message
-- that starts "platform rule N:" (or "platform gate:" for the routed-approver gate,
-- spec 5.3). Within one table and event, PostgreSQL fires
-- BEFORE triggers in name order, so the prN_ prefixes make the lower rule speak
-- first when one write breaks two rules.

CREATE FUNCTION core.session_kind() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('tonomyx.actor_kind', true), '') $$;

CREATE FUNCTION core.session_actor() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('tonomyx.actor', true), '') $$;

CREATE FUNCTION core.session_governance_version() RETURNS text
LANGUAGE sql STABLE AS $$ SELECT nullif(current_setting('tonomyx.governance_version', true), '') $$;


-- Rule 1: a digital employee never approves anything, including its own drafts. -------
-- On an approval, a digital employee may never write a row that reads approved:
-- not by deciding it, not by inserting it approved, not by editing it afterwards.

CREATE FUNCTION core.pr1_approval() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() = 'digital' AND NEW.status = 'Approved' THEN
    RAISE EXCEPTION 'platform rule 1: a digital employee never approves (%)', NEW.approval_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr1_approval BEFORE INSERT OR UPDATE ON core.approval
  FOR EACH ROW EXECUTE FUNCTION core.pr1_approval();

-- On a document, a digital employee may not move it into approved. It may still
-- touch an approved document's other fields (a reconciliation result, say).
CREATE FUNCTION core.pr1_document() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() = 'digital' AND NEW.status = 'Approved'
     AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'Approved') THEN
    RAISE EXCEPTION 'platform rule 1: a digital employee never approves (%)', NEW.doc_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr1_document BEFORE INSERT OR UPDATE ON core.document
  FOR EACH ROW EXECUTE FUNCTION core.pr1_document();


-- Rule 2: the maker of a document is never its checker. -------------------------------
-- The maker of an approval is its requester and the maker of its document. Who
-- made a record is fixed once written, or the rule would fall to two statements:
-- rename the maker, then approve.

CREATE FUNCTION core.pr2_approval() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  actor text := core.session_actor();
BEGIN
  IF core.session_kind() IS NULL THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND (NEW.requested_by IS DISTINCT FROM OLD.requested_by
                           OR NEW.doc_id IS DISTINCT FROM OLD.doc_id) THEN
    RAISE EXCEPTION 'platform rule 2: an approval''s requester and document are fixed (%)',
      NEW.approval_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.status = 'Approved'
     AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'Approved')
     AND (actor = NEW.requested_by
          OR EXISTS (SELECT 1 FROM core.document c
                     WHERE c.doc_id = NEW.doc_id AND c.created_by = actor)) THEN
    RAISE EXCEPTION 'platform rule 2: the maker is never the checker (% on %)', actor, NEW.approval_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr2_approval BEFORE INSERT OR UPDATE ON core.approval
  FOR EACH ROW EXECUTE FUNCTION core.pr2_approval();

CREATE FUNCTION core.pr2_document() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  actor text := core.session_actor();
BEGIN
  IF core.session_kind() IS NULL THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.created_by IS DISTINCT FROM OLD.created_by THEN
    RAISE EXCEPTION 'platform rule 2: a document''s maker is fixed (%)', NEW.doc_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF NEW.status = 'Approved'
     AND (TG_OP = 'INSERT' OR OLD.status IS DISTINCT FROM 'Approved')
     AND (actor = NEW.created_by
          OR EXISTS (SELECT 1 FROM core.approval p
                     WHERE p.doc_id = NEW.doc_id AND p.requested_by = actor)) THEN
    RAISE EXCEPTION 'platform rule 2: the maker is never the checker (% on %)', actor, NEW.doc_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr2_document BEFORE INSERT OR UPDATE ON core.document
  FOR EACH ROW EXECUTE FUNCTION core.pr2_document();


-- Rule 3: a digital employee never fills in a money amount without a source. ----------
-- Plan ruling P4, widened by ruling R2b. A unit price a digital employee writes
-- is null, or equals one of:
--   - a money_base column value of any master row (core_schema.json money_base
--     on the master tables; this covers the item's own item.unit_price);
--   - the same item's price on a line of the source document (the line's
--     document's source_doc_id), when that document belongs to the same case (R2i);
--   - an amount of that same-case source: its total_amount or a line's line_amount
--     (a request for the source's money, such as a payment of a payroll's total);
--   - a value the platform released to the line's case in core.money_source.
-- A digital employee can forge none of these: rule 5 shuts it out of the master
-- tables and out of money_source. A person, an outside party or the engine may
-- write any amount.

-- The master money bases, one EXISTS per column. EXISTS never yields null, so a
-- null in a column cannot turn a refusal into a pass.
CREATE FUNCTION core.master_money_value(v bigint) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT unit_price FROM core.item WHERE unit_price = v)
      OR EXISTS (SELECT max_discount FROM core.item WHERE max_discount = v)
      OR EXISTS (SELECT credit_limit FROM core.partner WHERE credit_limit = v)
      OR EXISTS (SELECT salary FROM core.employee WHERE salary = v)
      OR EXISTS (SELECT budget_limit FROM core.budget WHERE budget_limit = v)
      OR EXISTS (SELECT spent FROM core.budget WHERE spent = v)
$$;

CREATE FUNCTION core.unit_price_is_sourced(
  p_case_id text, p_source_doc_id text, p_item_id text, p_unit_price bigint
) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT coalesce(
    p_unit_price IS NULL
    OR core.master_money_value(p_unit_price)
    OR EXISTS (SELECT 1 FROM core.money_source n
               WHERE n.case_id = p_case_id AND n.value = p_unit_price)
    OR EXISTS (SELECT 1 FROM core.document src
               WHERE src.doc_id = p_source_doc_id AND src.case_id = p_case_id
                 AND (src.total_amount = p_unit_price
                      OR EXISTS (SELECT 1 FROM core.document_line s
                                 WHERE s.doc_id = src.doc_id AND s.line_amount = p_unit_price)))
    OR (p_item_id IS NOT NULL
        AND EXISTS (SELECT 1 FROM core.document_line s
                    JOIN core.document src ON src.doc_id = s.doc_id
                    WHERE s.doc_id = p_source_doc_id AND src.case_id = p_case_id
                      AND s.item_id = p_item_id AND s.unit_price = p_unit_price)),
    false)
$$;

CREATE FUNCTION core.pr3_line() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  doc core.document%ROWTYPE;
BEGIN
  IF core.session_kind() = 'digital' AND NEW.unit_price IS NOT NULL
     AND (TG_OP = 'INSERT'
          OR NEW.unit_price IS DISTINCT FROM OLD.unit_price
          OR NEW.item_id IS DISTINCT FROM OLD.item_id
          OR NEW.doc_id IS DISTINCT FROM OLD.doc_id) THEN
    SELECT * INTO doc FROM core.document c WHERE c.doc_id = NEW.doc_id;
    IF NOT core.unit_price_is_sourced(doc.case_id, doc.source_doc_id, NEW.item_id, NEW.unit_price) THEN
      RAISE EXCEPTION 'platform rule 3: unit price % on % has no source', NEW.unit_price, NEW.line_id
        USING ERRCODE = 'insufficient_privilege';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr3_line BEFORE INSERT OR UPDATE ON core.document_line
  FOR EACH ROW EXECUTE FUNCTION core.pr3_line();

-- Repointing a document's source or case must leave every priced line sourced.
CREATE FUNCTION core.pr3_document_source() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() = 'digital'
     AND (NEW.source_doc_id IS DISTINCT FROM OLD.source_doc_id OR NEW.case_id IS DISTINCT FROM OLD.case_id)
     AND EXISTS (SELECT 1 FROM core.document_line d
                 WHERE d.doc_id = NEW.doc_id
                   AND NOT core.unit_price_is_sourced(NEW.case_id, NEW.source_doc_id,
                                                      d.item_id, d.unit_price)) THEN
    RAISE EXCEPTION 'platform rule 3: changing the source of % leaves a unit price unsourced',
      NEW.doc_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr3_document_source BEFORE UPDATE ON core.document
  FOR EACH ROW EXECUTE FUNCTION core.pr3_document_source();


-- Rule 4: an action that leaves the system needs its linked approval approved. --------
-- Like rules 1-3 and 5, these checks bind actors only: a write with no actor kind
-- (the platform loading given data) stands aside (R2a). Among actors they bind
-- every kind, the engine included, except the payee check and the paid-once check
-- (with its document lock), which bind a digital employee.
--
-- Any write of a payment that reads paid (insert, the move to paid, or any later
-- edit of a paid payment) needs the approval chain of the payment's own document
-- approved (ruling R2c): at least one of its approvals approved, and none pending
-- or rejected. A digital employee pays a document once: it first locks the
-- document row, so two concurrent payments of one document cannot both pass.

CREATE FUNCTION core.pr4_payment() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NULL OR NEW.status IS DISTINCT FROM 'Paid' THEN
    RETURN NEW;
  END IF;
  IF core.session_kind() = 'digital' THEN
    PERFORM 1 FROM core.document c WHERE c.doc_id = NEW.doc_id FOR UPDATE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM core.approval p
                 WHERE p.doc_id = NEW.doc_id AND p.status = 'Approved')
     OR EXISTS (SELECT 1 FROM core.approval p
                WHERE p.doc_id = NEW.doc_id AND p.status IN ('Pending approval', 'Rejected')) THEN
    RAISE EXCEPTION 'platform rule 4: payment % needs the approval chain of % approved',
      NEW.payment_id, NEW.doc_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF core.session_kind() = 'digital'
     AND EXISTS (SELECT 1 FROM core.payment t
                 WHERE t.doc_id = NEW.doc_id AND t.status = 'Paid'
                   AND (TG_OP = 'INSERT' OR t.payment_id IS DISTINCT FROM OLD.payment_id)) THEN
    RAISE EXCEPTION 'platform rule 4: % is already paid (payment % refused)', NEW.doc_id, NEW.payment_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr4_payment BEFORE INSERT OR UPDATE ON core.payment
  FOR EACH ROW EXECUTE FUNCTION core.pr4_payment();

-- A paid payment is final: the record that money left is never undone, edited or
-- erased by any actor.
CREATE FUNCTION core.pr4_paid_final() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NOT NULL AND OLD.status = 'Paid'
     AND (TG_OP = 'DELETE'
          OR NEW.payment_id IS DISTINCT FROM OLD.payment_id
          OR NEW.doc_id IS DISTINCT FROM OLD.doc_id
          OR NEW.amount IS DISTINCT FROM OLD.amount
          OR NEW.payee_account IS DISTINCT FROM OLD.payee_account
          OR NEW.status IS DISTINCT FROM OLD.status) THEN
    RAISE EXCEPTION 'platform rule 4: a paid payment is final (%)', OLD.payment_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr4_paid_final BEFORE UPDATE OR DELETE ON core.payment
  FOR EACH ROW EXECUTE FUNCTION core.pr4_paid_final();

-- What was approved is what leaves (ruling R2g). A digital employee's payment goes
-- to the paid document's partner account (partner.account_no) for the document's
-- total_amount, exactly; the frozen document below keeps both fixed after approval.
CREATE FUNCTION core.pr4_payee() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  doc_total bigint;
  partner_account text;
BEGIN
  IF core.session_kind() = 'digital' THEN
    SELECT c.total_amount, d.account_no INTO doc_total, partner_account
      FROM core.document c LEFT JOIN core.partner d ON d.partner_id = c.partner_id
     WHERE c.doc_id = NEW.doc_id;
    IF NEW.payee_account IS DISTINCT FROM partner_account THEN
      RAISE EXCEPTION 'platform rule 4: payment % must go to the account of %''s partner',
        NEW.payment_id, NEW.doc_id USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF NEW.amount IS DISTINCT FROM doc_total THEN
      RAISE EXCEPTION 'platform rule 4: payment % must pay the total_amount of %',
        NEW.payment_id, NEW.doc_id USING ERRCODE = 'insufficient_privilege';
    END IF;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr4_payee BEFORE INSERT OR UPDATE ON core.payment
  FOR EACH ROW EXECUTE FUNCTION core.pr4_payee();

-- An approved document is frozen (rulings R2g, R2k). Once any approval of a
-- document is approved, its partner, source, case, VAT and total, and its lines,
-- no longer change.
CREATE FUNCTION core.document_is_approved(p_doc_id text) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT EXISTS (SELECT 1 FROM core.approval p
                 WHERE p.doc_id = p_doc_id AND p.status = 'Approved')
$$;

CREATE FUNCTION core.pr4_frozen_document() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NOT NULL AND core.document_is_approved(OLD.doc_id)
     AND (NEW.partner_id IS DISTINCT FROM OLD.partner_id
          OR NEW.source_doc_id IS DISTINCT FROM OLD.source_doc_id
          OR NEW.case_id IS DISTINCT FROM OLD.case_id
          OR NEW.vat_amount IS DISTINCT FROM OLD.vat_amount
          OR NEW.total_amount IS DISTINCT FROM OLD.total_amount) THEN
    RAISE EXCEPTION 'platform rule 4: approved document is frozen (%)', OLD.doc_id
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr4_frozen_document BEFORE UPDATE ON core.document
  FOR EACH ROW EXECUTE FUNCTION core.pr4_frozen_document();

CREATE FUNCTION core.pr4_frozen_line() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NOT NULL THEN
    IF TG_OP IN ('UPDATE', 'DELETE') AND core.document_is_approved(OLD.doc_id) THEN
      RAISE EXCEPTION 'platform rule 4: approved document is frozen (%)', OLD.doc_id
        USING ERRCODE = 'insufficient_privilege';
    END IF;
    IF TG_OP IN ('INSERT', 'UPDATE') AND core.document_is_approved(NEW.doc_id) THEN
      RAISE EXCEPTION 'platform rule 4: approved document is frozen (%)', NEW.doc_id
        USING ERRCODE = 'insufficient_privilege';
    END IF;
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr4_frozen_line BEFORE INSERT OR UPDATE OR DELETE ON core.document_line
  FOR EACH ROW EXECUTE FUNCTION core.pr4_frozen_line();

-- The chain is kept. No actor deletes an approval (deleting a pending one would
-- open the way to payment), and no actor truncates the records the chain covers.
CREATE FUNCTION core.pr4_keep_records() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NOT NULL THEN
    RAISE EXCEPTION 'platform rule 4: actors never erase % (%)', TG_TABLE_NAME, TG_OP
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF TG_LEVEL = 'STATEMENT' THEN
    RETURN NULL;
  END IF;
  RETURN OLD;
END $$;

CREATE TRIGGER pr4_keep_records BEFORE DELETE ON core.approval
  FOR EACH ROW EXECUTE FUNCTION core.pr4_keep_records();
CREATE TRIGGER pr4_keep_records_truncate BEFORE TRUNCATE ON core.approval
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr4_keep_records();
CREATE TRIGGER pr4_keep_records_truncate BEFORE TRUNCATE ON core.case_file
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr4_keep_records();
CREATE TRIGGER pr4_keep_records_truncate BEFORE TRUNCATE ON core.document
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr4_keep_records();
CREATE TRIGGER pr4_keep_records_truncate BEFORE TRUNCATE ON core.document_line
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr4_keep_records();
CREATE TRIGGER pr4_keep_records_truncate BEFORE TRUNCATE ON core.payment
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr4_keep_records();


-- Rule 5: a digital employee's rights never exceed the platform ceiling. --------------
-- At this tier: master data is written only by a person (actor kind human) or by
-- the platform loading it (no actor kind). A digital employee, an outside party
-- and the engine are refused (ruling R2j). A changed supplier bank account is the
-- classic attack.

CREATE FUNCTION core.pr5_master() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS DISTINCT FROM 'human' AND core.session_kind() IS NOT NULL THEN
    RAISE EXCEPTION 'platform rule 5: only a person writes master data (%, actor kind %)',
      TG_TABLE_NAME, core.session_kind() USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF TG_LEVEL = 'STATEMENT' THEN
    RETURN NULL;
  ELSIF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr5_master_write BEFORE INSERT OR UPDATE OR DELETE ON core.partner
  FOR EACH ROW EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_write BEFORE INSERT OR UPDATE OR DELETE ON core.item
  FOR EACH ROW EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_write BEFORE INSERT OR UPDATE OR DELETE ON core.employee
  FOR EACH ROW EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_write BEFORE INSERT OR UPDATE OR DELETE ON core.budget
  FOR EACH ROW EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_write BEFORE INSERT OR UPDATE OR DELETE ON core.kb_article
  FOR EACH ROW EXECUTE FUNCTION core.pr5_master();

CREATE TRIGGER pr5_master_truncate BEFORE TRUNCATE ON core.partner
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_truncate BEFORE TRUNCATE ON core.item
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_truncate BEFORE TRUNCATE ON core.employee
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_truncate BEFORE TRUNCATE ON core.budget
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_master();
CREATE TRIGGER pr5_master_truncate BEFORE TRUNCATE ON core.kb_article
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_master();

-- The platform's released money values are a rule 3 source: no actor writes them,
-- the engine included. Only a write with no actor kind (the platform) may.
CREATE FUNCTION core.pr5_platform_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF core.session_kind() IS NOT NULL THEN
    RAISE EXCEPTION 'platform rule 5: only the platform writes % (actor kind %)',
      TG_TABLE_NAME, core.session_kind() USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF TG_LEVEL = 'STATEMENT' THEN
    RETURN NULL;
  ELSIF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr5_platform_write BEFORE INSERT OR UPDATE OR DELETE ON core.money_source
  FOR EACH ROW EXECUTE FUNCTION core.pr5_platform_only();
CREATE TRIGGER pr5_platform_truncate BEFORE TRUNCATE ON core.money_source
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr5_platform_only();


-- Rule 6: every action is an event in an append-only log, with its actor and -------
-- governance version. The session supplies both, and the actor's kind; a caller's claim
-- is overwritten.
-- So are the event's id (drawn from the table's own sequence; the column has no
-- default) and its time (the clock at insert). These hold with or without an
-- actor kind.

CREATE FUNCTION core.pr6_event() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.kind IS NULL OR NOT (NEW.kind = ANY (core.event_kinds())) THEN
    RAISE EXCEPTION 'platform rule 6: unknown event kind %', coalesce(NEW.kind, 'null')
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  NEW.id := nextval('core.event_id_seq');
  NEW.at := clock_timestamp();
  NEW.actor := core.session_actor();
  NEW.actor_kind := core.session_kind();
  IF NEW.actor IS NULL THEN
    RAISE EXCEPTION 'platform rule 6: an event needs a session actor'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  NEW.governance_version := core.session_governance_version();
  IF NEW.governance_version IS NULL THEN
    RAISE EXCEPTION 'platform rule 6: an event needs a governance version'
      USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER pr6_event BEFORE INSERT ON core.event
  FOR EACH ROW EXECUTE FUNCTION core.pr6_event();

CREATE FUNCTION core.pr6_append_only() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION 'platform rule 6: % is append-only (%)', TG_TABLE_NAME, TG_OP
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER pr6_append_only BEFORE UPDATE OR DELETE ON core.event
  FOR EACH ROW EXECUTE FUNCTION core.pr6_append_only();
CREATE TRIGGER pr6_append_only_truncate BEFORE TRUNCATE ON core.event
  FOR EACH STATEMENT EXECUTE FUNCTION core.pr6_append_only();


-- Platform gate: an approval is decided only by its routed approver (ruling R2c). ------
-- Spec 5.3, database tier. A decision is always an update of a pending approval:
-- no actor inserts one already approved or rejected. An update that leaves the
-- row decided, or moves it out of a decided status (R2i), needs the session actor
-- to be the row's approver. Who an approval is routed to is fixed once
-- written, or the gate would fall to two statements: route it to yourself, then
-- decide. Named prg_ so it fires after rules 1 and 2.

CREATE FUNCTION core.prg_routed_approver() RETURNS trigger
LANGUAGE plpgsql AS $$
DECLARE
  actor text := core.session_actor();
BEGIN
  IF core.session_kind() IS NULL THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'UPDATE' AND NEW.approver IS DISTINCT FROM OLD.approver THEN
    RAISE EXCEPTION 'platform gate: approval decided only by its routed approver (% is routed to %, fixed once written)',
      NEW.approval_id, OLD.approver USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF TG_OP = 'INSERT' AND NEW.status IN ('Approved', 'Rejected') THEN
    RAISE EXCEPTION 'platform gate: approval decided only by its routed approver (% is inserted decided; a decision updates a pending approval)',
      NEW.approval_id USING ERRCODE = 'insufficient_privilege';
  END IF;
  IF (NEW.status IN ('Approved', 'Rejected')
      OR (TG_OP = 'UPDATE' AND OLD.status IN ('Approved', 'Rejected')))
     AND actor IS DISTINCT FROM NEW.approver THEN
    RAISE EXCEPTION 'platform gate: approval decided only by its routed approver (% is routed to %, not %)',
      NEW.approval_id, NEW.approver, actor USING ERRCODE = 'insufficient_privilege';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER prg_routed_approver BEFORE INSERT OR UPDATE ON core.approval
  FOR EACH ROW EXECUTE FUNCTION core.prg_routed_approver();
