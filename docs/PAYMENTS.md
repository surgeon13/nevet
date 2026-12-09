# Payments on the registers

Every point of sale on the map has a register ([the guide](GUIDE.md#the-register-pos-mode)).
Besides cash, a card on your own card machine, tokens and "other", which
the register only records, it can take money in three more ways:

- **Online, by QR code:** the customer scans the QR code on the register and
  pays on the payment company's own page, on their own phone: card, Bit,
  Apple Pay or Google Pay through **PayPlus**, or Bitcoin and Lightning
  through **BTCPay Server**. The register finishes the sale by itself when the
  money is in.
- **Your own payment link:** a Bit, PayBox or any other payment page you
  already have. The register shows its QR code, and you tap **Money arrived**
  when you see it in your app.
- **Wallets:** members top up a wallet at any register (in cash, by card or
  online), pay from it at any register by giving their name, and get what's
  left back in cash at the end. Wallets work like digital tokens for a
  festival, a club or a members' venue.

**Card numbers never reach Nevet.** Customers type them on the payment
company's page, never on the Pi, so the station stays out of the rules
for handling card data (PCI DSS). Nevet keeps a record of each payment:
how much, through whom, its reference, and what happened to it.

**Contents**

1. [Before using it for real (2027)](#before-using-it-for-real-2027)
2. [Try it now: test payments](#try-it-now-test-payments)
3. [Set up an account](#set-up-an-account)
4. [PayPlus: cards, Bit, Apple Pay, Google Pay](#payplus-cards-bit-apple-pay-google-pay)
5. [BTCPay Server: Bitcoin and Lightning](#btcpay-server-bitcoin-and-lightning)
6. [Your own payment link](#your-own-payment-link)
7. [Instant confirmations: NEVET_PUBLIC_URL](#instant-confirmations-nevet_public_url)
8. [On the register](#on-the-register)
9. [Self-service](#self-service)
10. [Refunds and voids](#refunds-and-voids)
11. [Wallets](#wallets)
12. [The numbers](#the-numbers)
13. [How it's kept safe](#how-its-kept-safe)

## Before using it for real (2027)

This is the technical side, ready to test. Before real customers pay
through it, go through these with an Israeli accountant or lawyer (this
isn't legal or financial advice):

- **Official receipts and tax invoices.** In Israel, software that keeps
  a business's books or issues its receipts must be registered with the
  Tax Authority. Nevet's register receipt is a record, marked "Not a tax
  invoice". Let the payment company issue the official document (PayPlus:
  `PAY_<X>_INVOICE=1` with Invoice+), or use an invoicing service, and
  check how cash and counter sales get their documents.
- **Who collects the money.** At a festival, each vendor should use their
  own payment account (each point of sale picks its own). An organizer
  collecting money for other vendors and paying them later is a regulated
  service in most countries.
- **Wallets.** Money paid into wallets belongs to the members until they
  spend it. Check how to keep it, report it and give it back, and what
  happens to balances left at the end.
- **Crypto.** Whether a business taking crypto for its own sales needs a
  licence, how it's taxed, the shekel value to record (BTCPay keeps the
  rate), and whether your bank accepts money that came from crypto.
- **PayPlus and BTCPay** were written from their API documentation. Run
  every step of the checklist below on their test systems first.

## Try it now: test payments

Add this line to the station's settings file (`~/nevet/.env`), then
restart Nevet (`sudo systemctl restart nevet-webapp` on the Pi,
`nevet restart` on a phone):

```bash
PAY_TEST=1
```

Every register now offers **🧪 Test payment**. It goes through every step a
real payment does: the QR code, the customer's page on their phone (with
**Pay (test)** and **Decline (test)** buttons), the register finishing by
itself, the receipt, voids and refunds. No money moves. Turn it off
(delete the line) before real use.

## Set up an account

An account is where the money goes. Accounts are set in the settings file,
never on a web page, so their keys never reach the database or a browser.
Each account is a block of lines named in capitals:

```bash
PAY_MAIN_PROVIDER=payplus          # payplus or btcpay
PAY_MAIN_LABEL=Card · Bit · Apple Pay
PAY_MAIN_API_KEY=...
```

Make as many as you need: `PAY_BAR_...` for the bar's own account,
`PAY_FOOD_...` for the food stall's, `PAY_COIN_...` for crypto. Restart
Nevet, then on each register open ☰ › **Payments** and pick the account for
that point of sale (only its crew can). An account with a key missing is
listed with what's missing and can't be picked.

## PayPlus: cards, Bit, Apple Pay, Google Pay

1. Open a PayPlus account. In its dashboard, find your **API key**,
   **secret key**, and the **UID of a payment page** (a payment page set
   to take charges in shekels).
2. Ask PayPlus for their **sandbox** (test) details first, and add them:

   ```bash
   PAY_MAIN_PROVIDER=payplus
   PAY_MAIN_API_KEY=your-api-key
   PAY_MAIN_SECRET_KEY=your-secret-key
   PAY_MAIN_PAGE_UID=your-payment-page-uid
   PAY_MAIN_SANDBOX=1
   PAY_MAIN_INVOICE=1     # optional: PayPlus issues the official receipt (Invoice+)
   ```

3. Set `NEVET_PUBLIC_URL` (below) so PayPlus can confirm payments at once.
4. **The sandbox checklist**, on a phone that isn't on the garden WiFi:
   - a sale: the QR code, paying on PayPlus's page, the register finishing
     by itself, the receipt;
   - a declined card: the order stays as a tab;
   - a cancelled payment, then the customer paying anyway: it shows under
     ☰ › Sales as "came in after being cancelled", to refund;
   - a void of a paid sale: the refund shows in PayPlus;
   - Bit, Apple Pay and Google Pay on PayPlus's page;
   - the receipt from Invoice+ (if you set `INVOICE=1`).
5. Then remove `PAY_MAIN_SANDBOX=1` and use the live keys.

Nevet asks PayPlus to make a payment page for the exact amount
(`PaymentPages/generateLink`), shows its link as a QR code, checks each
confirmation's signature (the `hash` header, HMAC-SHA256 with the secret
key), asks PayPlus again to be sure (`PaymentPages/ipn`), and refunds with
`Transactions/RefundByTransactionUID`.

## BTCPay Server: Bitcoin and Lightning

[BTCPay Server](https://btcpayserver.org) is free and open source: the
money goes straight to your own wallet. It needs a proper server (a
Pi 3B is too small); use your own server or a BTCPay host.

1. In BTCPay, make a **store** and connect its wallet (on-chain, and
   Lightning if you like).
2. Make an **API key** (Account › API keys) with permission to view and
   create invoices, change invoice status, and create pull payments
   (refunds).
3. In the store's **Webhooks**, add one pointing at
   `https://<NEVET_PUBLIC_URL>/api/pay/webhook/coin` for the invoice
   events, and copy its **secret**.
4. Add the account:

   ```bash
   PAY_COIN_PROVIDER=btcpay
   PAY_COIN_URL=https://btcpay.example.org
   PAY_COIN_STORE_ID=your-store-id
   PAY_COIN_API_KEY=your-api-key
   PAY_COIN_WEBHOOK_SECRET=the-webhook-secret
   PAY_COIN_REFUND_METHOD=BTC     # which coin refunds go out in (BTC by default)
   ```

Prices stay in shekels: BTCPay works out the amount of bitcoin at the
moment of paying, and keeps the rate. A refund is a link (QR code on the
register) that the customer opens to claim the money with their own wallet.

## Your own payment link

No account needed. On a register, ☰ › **Payments**, paste your payment link
(it must start with `https://`). `{amount}` in the link is replaced by the
amount (like `64.00`), and `{ref}` by the payment's number. The register shows
the link as a QR code, waits, and you tap **Money arrived** when you see
the money in your app. Refunds happen in your app; the register asks you to
confirm you did it.

## Instant confirmations: NEVET_PUBLIC_URL

Payment companies confirm a payment by sending a message to Nevet. For
that they need a public https address. On the Pi, Tailscale Funnel gives
one ([station guide](STATION.md#open-nevet-to-everyone-tailscale-funnel)):

```bash
NEVET_PUBLIC_URL=https://raspi03b.your-tailnet.ts.net
```

The messages go to `/api/pay/webhook/<account>`. Without the address, the
register asks the payment company every few seconds while it waits, which
works too: confirmations are just a little slower. Customers' phones also
come back to a "Paid, thank you" page there after paying.

## On the register

- **💵 Cash** and **💳 Card** take the money in one tap. **⋯ More** shows
  every way this register takes money: Cash, Card, Tokens and Other
  (recorded), the member's **Wallet** (when a member is on the order,
  with their balance), and the online ways (the place's account, its
  payment link, and Test payment when it's on).
- An online payment shows a **QR code** and a link. The register checks every
  few seconds and shows the receipt by itself. **Cancel** stops waiting.
  The order stays as a tab, to pay another way or try again.
- A declined or expired payment leaves the order as a tab too.
- ☰ › **Wallets**: pick a member to see their wallet, top it up (any
  way of paying, online too) or give it back in cash.
- ☰ › **Payments**: the place's online account and payment link.

## Self-service

A device at the stall can take orders by itself: customers tap what they
want, scan the QR code with their own phone and pay
([the guide](GUIDE.md#self-service-customers-buy-on-your-phone)). It uses
the place's online account when it has one (PayPlus or BTCPay, which
confirm by themselves), and otherwise the test payment (`PAY_TEST=1`).
A payment link (Bit, PayBox) isn't offered there: nobody would be at the
stall to tap "Money arrived".

With test payments, the QR code opens Nevet itself, so customers' phones
must reach it: on the same WiFi, Nevet gives the device's WiFi address
(even when it's opened as `localhost` on a phone running Nevet), or set
`NEVET_PUBLIC_URL`.

## Refunds and voids

Voiding a sale (☰ › Sales › a receipt › **Void this sale**) puts the stock
back and sends the money back the way it came:

| Paid with | The refund |
|---|---|
| Cash, card machine, tokens, other | You give it back by hand |
| Wallet | Back into the member's wallet at once |
| PayPlus | Refunded through PayPlus at once |
| BTCPay | A refund link (QR code) the customer claims with their wallet |
| Payment link | You refund it in your app, then confirm on the register |
| A wallet top-up | Taken back out of the wallet (only if it hasn't been spent), then refunded the way it was paid |

A payment that comes in after it was cancelled (the customer paid anyway)
is never lost: ☰ › **Sales** lists it with a **Refund** button.

## Wallets

- **Top up** at any register: ☰ › Wallets › the member › an amount › how they
  pay. Online top-ups reach the wallet when the money is in.
- **Pay** at any register: put the member on the order (👤 Member), then
  ⋯ More › **Wallet**. It can't go below zero.
- **Cash out** at the end: ☰ › Wallets › the member › **Give back**. The
  cash leaves the drawer, and closing the shift counts it.
- Members see their own wallet (balance and every move) under
  **Account › My wallet** (`/wallet`). The crew of a register serving them and
  the admin see it too; nobody else does.

## The numbers

The register's ☰ › Sales and the control room keep three amounts apart, so
wallets and tokens aren't counted twice:

- **Sold**: what the point of sale sold, however it was paid.
- **Money taken**: money that really came in here: cash, cards, online,
  wallet top-ups (minus cash-outs). Sales paid from wallets were paid in
  when the wallet was topped up.
- **Wallets**: topped up, paid from wallets, cashed out.

By payment, every online account is listed by its own name. The event's
JSON export has every point of sale's report, and ☰ › Sales › CSV has
every sale line.

## How it's kept safe

- Card numbers never reach Nevet. Customers pay on the payment company's
  page, on their own phone.
- Account keys live only in the settings file. Pages list accounts by
  name, never their keys.
- Prices always come from the register's menu on the server, never from the
  device. A payment's amount is fixed when it starts.
- Every message from a payment company must carry its signature (PayPlus:
  the `hash` header; BTCPay: `BTCPay-Sig`). Then Nevet asks the company
  again, and compares the amount and currency before anything counts as
  paid. A message that has already been acted on changes nothing the
  second time. One that couldn't be acted on yet is tried again.
- Only a place's crew (and the admin) use its register, start or refund
  payments, see wallets, and change how the place is paid.
- Every payment is kept: when it started, who started it, its reference
  at the payment company, when it was paid or refunded, and by whom.
