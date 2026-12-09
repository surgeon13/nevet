# The Nevet network

Every Nevet can send to and receive from other Nevets: a Pi in one garden,
a phone at a festival, a PC at a community garden across the country. Each
Nevet keeps its own garden, its own data and its own database. What travels
is what heroes choose to share: their hero (name, class and look) and their
passport (level, rank, jobs, plants, kilograms, events), kept up to date on
every linked Nevet by itself.

**Contents**

1. [Link two Nevets](#link-two-nevets)
2. [Share your hero](#share-your-hero)
3. [The same hero on several Nevets](#the-same-hero-on-several-nevets)
4. [Nevets nobody can reach](#nevets-nobody-can-reach)
5. [What's shared, and what never is](#whats-shared-and-what-never-is)
6. [Unlink and block](#unlink-and-block)
7. [How it works](#how-it-works)
8. [Troubleshooting](#troubleshooting)

## Link two Nevets

Open **🌍 Network** (on the home page, or `/network`). Only admins link
Nevets.

1. On the first Nevet: **Make an invite code**. It works once, for a week.
2. Send the code to the other Nevet's admin (a chat or an email), or let them
   scan the QR code.
3. On the second Nevet: paste it under **Or enter another Nevet's invite
   code**, then **Link**.

If the first Nevet can be reached from the second (the same WiFi, a
tailnet, or a public address), both are linked at once, and their shared
heroes show up within seconds. If not, see
[Nevets nobody can reach](#nevets-nobody-can-reach).

Each Nevet has a key fingerprint (like `0871-02ba-d064-29b1`), shown on the
Network page under **This Nevet**. Tell the other admin yours, so they can
check the Nevet they linked with is really yours.

**This Nevet** also sets:

- **Where other Nevets reach it.** Leave it empty and Nevet uses
  `NEVET_PUBLIC_URL`, or the address on the WiFi it was last opened at (the
  page shows it). For a Pi and a phone on the same WiFi, the WiFi address is
  enough (like `http://192.168.1.23:8000`). For Nevets in other places, use
  a public address (Tailscale Funnel or a Cloudflare tunnel,
  [station guide](STATION.md#open-nevet-to-everyone-tailscale-funnel)) or a
  shared tailnet.
- **Area** and **About**: a line or two other Nevets see.

Linked Nevets swap every five minutes, and soon after something changes.
Admins can **⇅ Swap now**.

## Share your hero

Sharing is each hero's own choice, and it's off until they turn it on: on
the Network page, **Share my hero with linked Nevets**. Their hero then shows
under **Heroes on linked Nevets** on every linked Nevet, with its 3D
portrait, and stays up to date there: a new look, a new level, more jobs
done. Turn it off and the hero is removed from the other Nevets too.

Heroes without their own sign-in (like children's heroes, which a parent
looks after) are never shared.

## The same hero on several Nevets

Dana is a hero on the farm and on the community garden. On each Nevet, she
finds her other hero under **Heroes on linked Nevets** and taps **That's
me**. (A Nevet also shows **They say they're you** when the other hero said it
first.) When both heroes have said it about each other, the link is
**confirmed**:

- her hero page on each Nevet shows **🌍 Also a hero at …** with the other
  hero's live passport (members see it; visitors don't);
- with **Keep the same look on all my Nevets** ticked on both, a new look on
  one is put on the other by itself.

XP and powers never travel: they only grow from garden work on each Nevet.
Names stay each Nevet's own (a name may be taken on another Nevet).

## Nevets nobody can reach

A Nevet behind home WiFi can't be reached from outside, but it still sends
and receives: it **calls** the Nevets it's linked to, and each call carries
both ways. Only one of two linked Nevets needs to be reachable.

Two Nevets that can't reach each other still talk through a Nevet they're
both linked to (a "hub": a Nevet with a public address, say on a PC or a
small server). Link both to the hub first. Then link them to each other with
an invite code as usual: the code's "hello" goes through the hub, and from
then on the hub carries their entries both ways. The hub only carries a
Nevet's entries to Nevets that Nevet is linked with itself, and it can't
change them (each is signed by the Nevet that made it).

## What's shared, and what never is

| Goes to linked Nevets | Never leaves the Nevet |
|---|---|
| The Nevet's name, area, about, address, and which Nevets it's linked to | Garden notes, logs, photos, the map |
| Heroes who chose to share: name, class, look, the date they joined | Family, connections, groups |
| Their passport: level, rank, XP, jobs, plants, kg harvested and fed to worms, events | Passwords, sign-ins, invite links |
| Their "that's me" links to their heroes on other Nevets | Heroes who didn't choose to share, children's heroes |
| | Registers, sales, payments, wallets |

Visitors (without an account) don't see the Network page.

## Unlink and block

- **Unlink**: stop swapping with a Nevet and forget everything it sent. What
  it already received from this Nevet stays with it (until it unlinks too).
- **Block**: unlink, and it can't link again with an old invite code.

## How it works

`webapp/network.py`. Each Nevet keeps a **feed**: entries it shares, each
one numbered in order and signed with the Nevet's Ed25519 key (the key that
signs hero cards). A newer entry about the same thing replaces the older one,
so only the newest is kept; a removed hero goes out as an empty entry.

Linked Nevets swap feeds with one signed call, `POST /api/net/sync`
([API](API.md#the-nevet-network-networkpy)): the caller sends the entries the
other doesn't have yet (by the last number it said it had) and says how far
it has each feed; the answer brings back what the caller lacks. Every call
and answer is signed, carries the time (up to a day off is fine) and names
the Nevet it's for. Every entry is checked against its maker's key before
it's kept, and carried on unchanged.

Invite codes (`NEVETLINK1:` + compressed, signed JSON) carry the Nevet's
name, key, address, a one-time token and an expiry. Entering one links the
other Nevet here and sends a signed hello with the token, directly or
through linked Nevets.

## Troubleshooting

- **"couldn't reach it"**: check the address on the other Nevet's Network
  page, that it's running, and that both are on the same WiFi (or the
  address is public). Guest WiFi networks often keep devices apart.
- **"That call's time is more than a day off"**: the Nevet's clock is wrong
  (a Pi without internet). Fix the time, then swap again.
- **Linked on one side only**: the other Nevet can't be reached and hasn't
  called yet. It links when it calls (every five minutes), through a Nevet
  both are linked to, or when its admin enters this Nevet's code too.
- `nevet logs` (phone) or the station's log page shows each swap that failed.
