# MeterFlow — usage-based billing engine

MeterFlow ingests raw usage events, prices them under configurable, versioned plans, produces
invoices that can be traced line by line, and shows each customer a running bill during the month.

It is a **Spring Boot 3.5 / Java 21 modular monolith** (Spring Modulith 1.4) on **PostgreSQL**, with
the billing run on **Spring Batch**, inter-module events through the **Spring Modulith event
publication registry**, optional **Kafka** ingestion, and a full **interactive web console** for
operators plus a **customer portal**.

---

## 1. Quick start

**Option A: everything in Docker (one command)**

```bash
docker compose up --build        # PostgreSQL 16 + Kafka 4.1 (KRaft) + MeterFlow, demo data, Kafka ingestion
```

**Option B: run from source** (Java 21, Maven 3.9+, any PostgreSQL 14+)

```bash
docker compose up -d postgres                      # or your own PostgreSQL with databases meterflow + meterflow_test
mvn spring-boot:run -Dspring-boot.run.profiles=demo
# optional Kafka ingestion: docker compose up -d kafka, then add
#   -Dspring-boot.run.arguments=--meterflow.ingestion.transport=kafka
```

The `demo` profile seeds metrics, two plans (one in BDT, one in USD with a 14-day trial), VAT 15 %,
two customers (`acme`, `globex`) and ~4,800 usage events, and turns on **time travel** (see below).
Then open:

| What | URL |
|------|-----|
| **Operator web console** (dashboard + every feature) | <http://localhost:8080/> |
| **Customer portal** (live spend, budget, invoices, messages; refreshes every 30 s) | <http://localhost:8080/portal.html?customer=acme> |
| Interactive API docs (Swagger UI) | <http://localhost:8080/swagger-ui.html> |
| Module structure (Spring Modulith) | <http://localhost:8080/actuator/modulith> |

### Accounts and sign-in

Every page needs a sign-in. Opening <http://localhost:8080/> shows the **login page**
(`/login.html`). Operators land on the console; customers land on their own portal.

| Username | Password | Role | Lands on |
|----------|----------|------|----------|
| `admin` | `admin123` | ADMIN | operator console (all features, user management) |
| `acme` | `acme123` | CUSTOMER (customer `acme`) | Acme's portal only |
| `globex` | `globex123` | CUSTOMER (customer `globex`) | Globex's portal only |

* `admin` is created on first start in every profile (password from `ADMIN_PASSWORD`, default
  `admin123`; change it under *Users & access*). `acme` and `globex` exist only in the `demo` profile,
  and the login page shows one-click buttons for them there.
* **Sign-up** (`/signup.html`): a new customer enters name, e-mail, username, password and picks a
  plan. This creates the customer, subscribes it (with the plan's free trial, if any) and signs it in.
* **Sign out** is in the console sidebar and the portal header.
* **Users & access** (console) lists accounts with their last sign-in; admins create operator or
  customer logins, disable accounts and reset passwords.
* A customer can only reach its own customer record, live spend, budget, payment method, payments,
  notifications and invoices (including the printable invoice and line traces). Everything else
  returns **403**. `SecurityIT` checks these rules.
* API clients (for example the systems that send usage events) use **HTTP Basic** with an
  account, e.g. `curl -u admin:admin123 …`. Browsers use a session cookie, and every change is
  protected against CSRF with a token cookie that the pages send back in the `X-XSRF-TOKEN` header.
* Passwords are stored as BCrypt hashes in the `app_user` table.

Without Docker, point the app at any PostgreSQL 14+ with `DB_URL`, `DB_USER`, `DB_PASSWORD`
(tests use `TEST_DB_URL`, default `jdbc:postgresql://localhost:5432/meterflow_test`).

### Running the tests

```bash
mvn test        # 49 tests: unit, module verification, integration (needs the PostgreSQL above), QA1 at 50k events
                # KafkaIngestionIT runs only when a broker is on localhost:9092 (docker compose up -d kafka)
mvn test -Pqa   # full-size benchmarks: QA1 with 1,000,000 events, QA2 load test, QA3 with 10,000 customers
python3 scripts/kill_restart_test.py target/meterflow-1.0.0.jar 8000   # real kill -9 during a billing run (QA3)
```

`ModularityTests` also writes module diagrams (PlantUML + AsciiDoc) to `target/spring-modulith-docs`.

### Web console guide

The console (`/`) is a single-page app (plain HTML/CSS/JavaScript, no build step) served by the same
Spring Boot application and talking only to the public REST API.

| Screen | What you can do | FR |
|--------|-----------------|----|
| Login / Sign-up | Sign in as operator or customer, customer self sign-up, sign out | all |
| Users & access | Operator and customer accounts: create, disable, reset password, last sign-in | security |
| Dashboard | KPIs (customers, events, invoiced, outstanding), events-per-day and revenue-per-month charts, subscription/invoice/event/account status, recent billing runs and notifications, guided demo | all |
| Requirements map | Every FR / QA mapped to the screen and test that shows it | all |
| Customers | Create customers (optionally subscribe at once). Customer drawer: payment card (OK / declining / insufficient funds), change plan now (prorated) or at period end, migrate plan version, pause / resume / cancel, live spend with per-charge lines, budget, prepaid credit top-up and ledger, payments and dunning cases, invoices, notifications, link to the portal | FR4, FR6, FR7, FR8 |
| Subscriptions | All subscriptions with status, phases and pending changes; create with trial | FR4 |
| Usage events | Send up to 1,000 events (now / late / spread over 7 days), resend the same batch to see duplicates ignored, recent events with billing status, process queue | FR1, FR2 |
| Metrics | Define metrics: SUM / COUNT / MAX / UNIQUE_COUNT / LATEST, property filters | FR2 |
| Plans & pricing | Visual plan designer (flat, per unit, graduated, volume, package, per seat, free units, minimum commitment) with JSON view and **price preview** for any usage; editing creates a new version | FR3, FR10, QA4 |
| Tax rules | VAT and other rates | FR5 |
| Plan simulator | Re-price a customer's last period under any plan version and compare with the real invoice | FR10 |
| Billing runs | Run now or for a chosen time, run history (status, billed, finalised, duration, restarts) | FR5, QA3 |
| Invoices | Filter; invoice drawer with finalise, pay, printable HTML invoice, **Trace** on every line (calculation steps, price rule, tax rule, sample events, live re-count), credit notes, text rendering | FR5, FR6, QA5 |
| Dunning | All cases with retry count, state, next action; process due retries | FR8 |
| Webhooks | Add endpoints (a local receiver is built in), delivery log with attempts, signatures and responses, replay | FR9 |
| Notifications | Every customer notification (mock e-mail) | FR7, FR8 |

Screenshots of every main screen are in [`docs/screenshots/`](docs/screenshots/).

**Time travel (demo only).** Billing periods last a month, so the top bar has *+1h / +1d / +7d / +30d /
Reset* buttons that move the application's business clock forward (`POST /api/v1/clock/advance`).
Trials convert, periods close, dunning retries and suspensions happen exactly as they would in real
time. The offset is stored in the database so it survives a restart. The endpoints return 403 outside
the `demo` profile.

**Five-minute demo:** sign in as `admin`, open `acme` in Customers and set a budget → send events in Usage events, then
resend them (duplicates ignored) → **+30d**, Billing runs → *Run billing now* → open the invoice, press
*Trace* on a line, issue a credit note → set acme's card to *Declining card*, **+30d**, run billing,
then **+1d / +7d / +7d** and watch Dunning go to past due and suspended (and the customer portal show
it) → Webhooks shows the signed deliveries → Simulator re-prices the month under plan v2 → sign out and sign in as `acme` to see the same account from the customer side.

---

## 2. Architecture

```
com.meterflow
├── shared          Money, Period, BillingCalendar, Clock, error handling, event retry   (open shared kernel)
├── metering        event ingestion, idempotency, billable metrics, aggregation, queue worker
├── catalogue       plans + immutable plan versions, tax rules, pricing engine (named interface "pricing")
├── subscriptions   customers, subscriptions, phases, pauses, trials (State pattern)
├── invoicing       billing run (Spring Batch), invoices, credits, credit notes, tracing, simulator, live spend, budgets
├── payments        mock payment provider, dunning (State pattern), account standing
├── notifications   customer notifications (mock e-mail), webhooks (HMAC, retries, log, replay)
├── reporting       read-only dashboard API for the web console
├── identity        accounts, login / sign-up / logout, roles and per-customer access rules (Spring Security)
└── demo            demo data + local webhook receiver (profile "demo" only)
```

Allowed dependencies (verified by `ModularityTests`, no cycles):

```
metering  ← catalogue ← subscriptions ← invoicing ← payments ← notifications
   ↑______________________________________|            |
   └── CustomerAccessPolicy SPI (implemented by subscriptions and payments)
```

* Each module exposes only its base package (API types, events); everything in `internal` is hidden.
* Modules talk through **domain events** (`InvoiceFinalised`, `UsageRecorded`, `PaymentFailed`,
  `AccountStatusChanged`, `UsageThresholdReached`) delivered by `@ApplicationModuleListener`. Events are
  stored in the `event_publication` table in the publisher's transaction, so a crash never loses one;
  incomplete publications are re-submitted every minute and on restart. Listeners are idempotent.
* Metering does not depend on payments or subscriptions: they plug in through the
  `CustomerAccessPolicy` SPI (unknown customer, suspended account).

### Ingestion path (decoupled from billing)

`POST /api/v1/events/batch` does one thing: a single `INSERT … SELECT FROM unnest(…) ON CONFLICT
(customer_id, idempotency_key) DO NOTHING` for the whole batch. The `usage_event` table doubles as an
**outbox-backed queue**: `IngestionWorker` consumes new rows with `FOR UPDATE SKIP LOCKED` and publishes
`UsageRecorded`, which refreshes live estimates and checks budgets. The billing run reads the same table
independently, so ingestion latency is unaffected by billing (see QA2).

**Kafka transport (optional, `meterflow.ingestion.transport=kafka`).** The API validates the batch
and publishes every valid event to the `meterflow.usage-events` topic (key = customer id, so a
customer's events stay ordered on one partition; idempotent producer, `acks=all`). It answers only
after the broker has acknowledged, so an accepted event is never lost. `KafkaUsageConsumer` reads the
topic in batches and runs the same `INSERT … ON CONFLICT DO NOTHING`, committing offsets after the
insert: at-least-once delivery plus an idempotent write means every event is stored exactly once, even
when Kafka redelivers or the client resends. In this mode the response reports `queued` instead of
`accepted/duplicates`, because de-duplication happens in the consumer. Everything after the
`usage_event` table is identical in both modes. Measured against a local Kafka 4.1 broker: 2 × 200
identical events sent → 200 stored, consumer lag 0 (`KafkaIngestionIT` checks the same with 500).

### Exactly-once billing

1. A billing run claims a customer's unbilled events by stamping them with the new invoice's id
   (`UPDATE … SET invoice_id = ? WHERE invoice_id IS NULL AND occurred_at < period_end`).
2. The invoice, its lines, the event claims and the subscription's move to the next period are
   committed in **one transaction**.
3. `UNIQUE (subscription_id, period_start)` on `invoice` makes a second invoice for the same period
   impossible, even if two runs overlapped.

A crash rolls back the whole chunk; a restart finds the subscriptions that are still due and bills them.

### Late events (FR1)

Claimed events are classified: events in the current period are `BILLED`; events of an earlier,
already invoiced period are `ADJUSTMENT` if they arrived within 72 h of that period's end, otherwise
`EXPIRED` (kept, never charged); events with no billable period (trial, before the subscription)
are `UNBILLABLE`. An adjustment line is

```
price(all charged events of that period) − price(events charged before)
```

computed per charge with the plan version of that period, so tiers and free allowances stay correct.

---

## 3. Requirement coverage

| Req | What is implemented | Where / how verified |
|-----|--------------------|----------------------|
| FR1 | Batch API ≤ 1,000 events, per-event validation, duplicates ignored (per customer + idempotency key), late events within 72 h → adjustments (re-checking minimum commitment and seats); database or Kafka transport | `metering`, `IngestionIT`, `KafkaIngestionIT`, `BillingIT.lateEvents…`, `BillingIT.lateAdjustmentsReCheck…` |
| FR2 | Metrics with SUM, COUNT, MAX, UNIQUE_COUNT, LATEST over the quantity or a property, with property filters (single value or list) | `Aggregation`, `BillingIT.allAggregations…` |
| FR3 | Charges: flat fee, per unit, graduated, volume, package, per seat; free allowances; minimum commitment; BDT or USD, one currency per subscription | `catalogue.pricing`, `PricingEngineTest`, `BillingIT.currencyIsFixed…` |
| FR4 | Create, upgrade/downgrade immediately (prorated) or at period end, pause, resume, cancel (now or at period end), trials convert or expire automatically | `subscriptions`, `BillingIT` (upgrade, downgrade, pause, trial, cancel tests) |
| FR5 | Billing run per customer billing date: draft → finalise; every line shows quantity, events, price rule, calculation steps and the tax rule (e.g. VAT 15 %) | `BillingJobConfig`, `BillingIT.billsAFullPeriod…` |
| FR6 | Prepaid credit wallet used before charging; credit notes (reduce amount due, or refund to wallet if paid); late adjustments on the next invoice | `CreditService`, `BillingIT.prepaidCredits…` |
| FR7 | Live spend API + customer portal (auto-refresh 30 s), cached ≤ 30 s and evicted on new usage; estimate includes pending late adjustments; budgets with alerts at 50/80/100 % (once per period) | `LiveSpendService`, `BudgetService`, `portal.html`, `LiveSpendIT` |
| FR8 | Mock provider; retries on days 1, 3, 7; then past due; suspended on day 14 (configurable); a new card retries open invoices at once; reactivated on payment; notification at each step; suspended accounts cannot send usage | `payments`, `DunningIT` |
| FR9 | `invoice.finalised`, `payment.failed`, `usage.threshold_reached`; HMAC-SHA256 signature; exponential backoff (30 s … 6 h, 8 attempts); every attempt logged; manual replay | `WebhookService`, `WebhookIT` |
| FR10 | Editing a plan creates version n+1; subscriptions stay on their version until migrated; simulator re-prices last month under any version | `PlanCatalogue`, `SimulatorService`, `BillingIT.planEdits…` |

### Quality attributes — measured results

Measured on the build machine on 2026-12-09 (4 vCPU container, PostgreSQL 16 and Kafka on the same host, `mvn test -Pqa`):

| QA | Target | Result |
|----|--------|--------|
| QA1 Accuracy | 1,000,000 events, 3 % duplicates, 2 % late; match independent recomputation to the paisa; nothing billed twice | **Passed.** 1,000,000 sent → 970,000 accepted, 30,000 duplicates ignored, 20,000 late events billed as adjustments. 500 customers, expected 1,132,213.11 BDT, billed 1,132,213.11 BDT (pre-tax). Every charge, every event count and every invoice's tax arithmetic matched; every event sits on exactly one invoice. |
| QA2 Ingestion | 2,000 events/s, p95 ≤ 100 ms, also during a billing run | **Passed.** 2,003 ev/s alone: p50 9 ms, p95 17 ms, p99 54 ms. 2,001 ev/s during the 10,000-customer billing run: p50 8 ms, p95 22 ms, p99 33 ms. 0 errors. (HTTP, batches of 100 events.) |
| QA3 Billing run | 10,000 customers ≤ 10 min; killed halfway, restart with no duplicate invoice | **Passed.** 10,000 invoices created and finalised in 107.3 s while the QA2 load ran at the same time (32.5 s in an earlier run on a quieter machine). Second run crashed after 4,850 invoices, restarted, completed in 32.3 s in total; 0 duplicates, 0 unbilled events. Real `kill -9` result below. |
| QA4 Pricing agility | New plan by configuration only; new charge type without editing existing pricing classes | **Passed.** Plans are JSON (`POST /api/v1/plans`). `PricingEngineTest.newChargeTypeNeedsNoChangeToExistingClasses` adds a `capped_per_unit` charge in a new class + factory only. |
| QA5 Transparency | Any line traced in one API call; live estimate within 1 % of final | **Passed.** `GET /api/v1/invoices/{id}/lines/{lineId}/trace` returns the metric, price rule, calculation steps, tax rule, sample events and a live re-count (`matches: true`). `LiveSpendIT` shows the estimate is identical to the final invoice for the same events (it uses the same pricing code). |

QA3 is checked two ways:

* In `mvn test -Pqa`, `BillingFaultInjector` throws inside the chunk transaction after N subscriptions,
  like a crash, and the run is then restarted.
* **With a real `kill -9`** (`scripts/kill_restart_test.py`): 8,000 customers and 24,000 events, the
  billing run was started and the JVM was killed with SIGKILL after 7.4 s, when 2,950 invoices
  existed. On restart the abandoned execution was marked `FAILED`; re-running the same run time
  restarted it and it completed in 45.7 s. Result: **8,000 invoices, 8,000 distinct periods, all
  finalised, 24,000 / 24,000 events billed once, total 2,009,760.25 BDT = the total computed
  independently by the script. PASS.**

---

## 4. Design patterns

| Pattern | Where |
|---------|-------|
| Strategy | `Charge` implementations (one per charge type); `Aggregation` enum constants render their own SQL |
| Composite | `CompositeCharge` (a plan is a charge made of charges); `ChargeResult.leaves()` become invoice lines |
| Decorator | `FreeAllowance`, `MinimumCommitment` wrap any charge / plan |
| Visitor | `InvoiceLineVisitor`: `TaxVisitor` (per-line VAT), text and HTML invoice renderers |
| State | `SubscriptionState` (trialing/active/paused/ended transitions); `DunningState` (retrying → past due → suspended → resolved) |
| Template Method | `BillingTemplate.compute()` fixes the billing steps; `PeriodCloseBilling`, `EstimateBilling`, `SimulationBilling` fill them in |
| Builder | `Invoice.builder()` computes tax per line and all totals in `build()` |
| Observer | `@ApplicationModuleListener`s: webhooks, notifications, payments and budgets react to domain events |
| Factory / plug-in | `ChargeFactory` beans discovered by `PricingEngine` (QA4) |

Persistence details: `Money` value object (BigDecimal, 2 decimals, HALF_UP, one rounding per line),
optimistic locking (`@Version` on subscriptions, invoices, wallets, dunning cases, account standing),
idempotency keys on events, deterministic event ids on webhook deliveries, Flyway migrations.

---

## 5. API tour

All endpoints are under `/api/v1`. Timestamps are ISO-8601 UTC. Every call needs an account:
add `-u admin:admin123` to the commands below (left out to keep them short).

```bash
# metric, tax rule, plan
curl -XPOST localhost:8080/api/v1/metrics -H 'content-type: application/json' \
  -d '{"code":"api_calls","name":"API calls","aggregation":"SUM","filters":{"region":"ap-south"}}'
curl -XPOST localhost:8080/api/v1/tax-rules -H 'content-type: application/json' -d '{"code":"VAT15","name":"VAT","rate":0.15}'
curl -XPOST localhost:8080/api/v1/plans -H 'content-type: application/json' -d '{
  "code":"pro","name":"Pro","currency":"BDT","trialDays":0,
  "definition":{"charges":[
    {"type":"flat_fee","name":"Platform fee","amount":"2000"},
    {"type":"graduated","name":"API calls","metric":"api_calls","freeUnits":10000,
     "tiers":[{"upTo":100000,"unitPrice":"0.05"},{"upTo":null,"unitPrice":"0.03"}]}],
   "minimumCommitment":"3000"}}'
curl -XPUT localhost:8080/api/v1/plans/pro -H 'content-type: application/json' -d '{"definition":{...}}'   # → version 2

# customer + subscription
curl -XPOST localhost:8080/api/v1/customers -H 'content-type: application/json' -d '{"id":"acme","name":"Acme","taxRuleCode":"VAT15"}'
curl -XPOST localhost:8080/api/v1/subscriptions -H 'content-type: application/json' -d '{"customerId":"acme","planCode":"pro"}'

# usage
curl -XPOST localhost:8080/api/v1/events/batch -H 'content-type: application/json' -d '{"events":[
  {"customerId":"acme","metric":"api_calls","quantity":120,"timestamp":"2026-12-08T10:00:00Z",
   "idempotencyKey":"req-1","properties":{"region":"ap-south","endpoint":"/v1/chat"}}]}'

# live spend, budget
curl localhost:8080/api/v1/customers/acme/live-spend
curl -XPUT localhost:8080/api/v1/customers/acme/budget -H 'content-type: application/json' -d '{"amount":5000}'

# billing run (normally hourly; each subscription is billed when its own period ends)
curl -XPOST localhost:8080/api/v1/billing-runs -H 'content-type: application/json' -d '{"runAt":"2027-01-09T00:00:00Z"}'
curl "localhost:8080/api/v1/invoices?customerId=acme"
curl localhost:8080/api/v1/invoices/{id}/render          # plain text; /html for HTML
curl localhost:8080/api/v1/invoices/{id}/lines/{lineId}/trace

# credits, credit notes
curl -XPOST localhost:8080/api/v1/customers/acme/credits -H 'content-type: application/json' -d '{"currency":"BDT","amount":1000}'
curl -XPOST localhost:8080/api/v1/invoices/{id}/credit-notes -H 'content-type: application/json' -d '{"amount":200,"reason":"dispute"}'

# subscription changes
curl -XPOST localhost:8080/api/v1/subscriptions/{id}/change-plan -H 'content-type: application/json' -d '{"planCode":"enterprise","timing":"IMMEDIATE"}'
curl -XPOST localhost:8080/api/v1/subscriptions/{id}/migrate -H 'content-type: application/json' -d '{"version":2,"timing":"PERIOD_END"}'
curl -XPOST localhost:8080/api/v1/subscriptions/{id}/pause      # /resume, /cancel?timing=PERIOD_END

# simulator: last month's invoice under plan pro v2
curl "localhost:8080/api/v1/simulator?customerId=acme&planCode=pro&version=2"

# payments & dunning (mock tokens: tok_ok, tok_fail, tok_insufficient)
curl -XPUT localhost:8080/api/v1/customers/acme/payment-method -H 'content-type: application/json' -d '{"token":"tok_fail"}'
curl localhost:8080/api/v1/customers/acme/payments
curl -XPOST localhost:8080/api/v1/invoices/{id}/pay

# webhooks
curl -XPOST localhost:8080/api/v1/webhooks/endpoints -H 'content-type: application/json' \
  -d '{"url":"http://localhost:8080/demo/webhooks","eventTypes":"invoice.finalised,payment.failed,usage.threshold_reached"}'
curl localhost:8080/api/v1/webhooks/deliveries
curl -XPOST localhost:8080/api/v1/webhooks/deliveries/{id}/replay
curl localhost:8080/api/v1/customers/acme/notifications
```

Webhook signature: header `MeterFlow-Signature: t=<unix seconds>,v1=<hex>` where
`v1 = HMAC_SHA256(secret, t + "." + body)`. Other headers: `MeterFlow-Event`, `MeterFlow-Delivery`.

### Charge types (plan JSON)

| type | fields |
|------|--------|
| `flat_fee` | `amount` (prorated by time) |
| `per_unit` | `metric`, `unitPrice` |
| `graduated` | `metric`, `tiers: [{upTo, unitPrice, flatFee?}]`, last `upTo` = null |
| `volume` | same as graduated; all units at the tier the total lands in |
| `package` | `metric`, `packageSize` (default 1000), `packagePrice` (per started package) |
| `per_seat` | `metric` (seat count, e.g. LATEST of `active_seats`) or fixed `seats`, `unitPrice` (prorated) |
| any usage charge | optional `freeUnits` (free allowance, applied before tiers) |
| plan level | optional `minimumCommitment` (prorated top-up line) |

---

## 6. Business rules and simplifications (please read)

These are decisions I made where the brief left room; all are configurable or easy to change.

* **Billing periods** are monthly, anchored on the subscription's start day (or the trial end), in UTC.
* **Everything is billed in arrears** at period end, including flat fees. Fixed charges (flat fee,
  per seat) are prorated by time on each plan and exclude paused time; usage charges are priced
  per plan segment and **tiers are not prorated** (a mid-month upgrade starts the new plan's tiers at 0).
* **Free allowances apply before tiers**: with 10,000 free units and a first tier "up to 100,000",
  the first tier covers billable units 1–100,000 after the allowance.
* **Pausing** stops fixed fees; usage sent while paused is still billed.
* **Trial usage is free** and recorded as `UNBILLABLE`. A trial with `autoConvert=false` expires.
* **Late adjustments** re-price the whole earlier period (usage, per-seat and minimum commitment):
  e.g. a period billed at a 1,000 minimum whose late usage brings it to 1,250 gets a +250 adjustment.
* **Tax** is one rate per customer (e.g. VAT 15 %), computed per line and rounded per line. Because of
  that, tax on (invoice line + later adjustment) can differ by one paisa from tax on the combined amount.
* **Ingestion** rejects events older than 40 days or more than 5 minutes in the future.
* **Dunning**: retries 1, 3 and 7 days after the first failure, past due after the day-7 retry fails,
  suspended on day 14. Saving a new card immediately retries every unpaid invoice of that customer.
* **Live estimate** covers the current period plus late adjustments that the next invoice will carry.
* **Time travel** exists only in the `demo` profile.
* **Sign-in** uses accounts stored in the database (no external identity provider, no e-mail
  verification or password-reset e-mails). Payments and e-mails are mocked.
* Spring Boot **3.5** / Modulith **1.4** were chosen over the newer Boot 4 line for stability of the
  Batch and Modulith APIs used here.

---

## 7. Project layout

```
src/main/java/com/meterflow/<module>/          public API (services, records, events)
src/main/java/com/meterflow/<module>/internal  entities, repositories, controllers, implementations
src/main/resources/db/migration/                V1 full schema, V2 demo clock offset, V3 user accounts
src/main/resources/static/index.html            operator web console (js/pages-*.js, css/app.css)
src/main/resources/static/portal.html           customer portal (spend.html redirects here)
src/main/resources/static/login.html, signup.html  sign-in and customer sign-up pages
src/main/java/com/meterflow/identity/           accounts, Spring Security configuration, access rules
src/main/java/com/meterflow/reporting/          read-only dashboard API
src/test/java/com/meterflow/...                 unit, integration and QA tests (qa/ = benchmarks)
scripts/kill_restart_test.py                    real kill -9 crash test for QA3
Dockerfile, docker-compose.yml                  container image; PostgreSQL + Kafka + app
```
