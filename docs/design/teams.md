# Design: teams and subscriptions inside one company

How several teams of a company can use one Meadas: each with its own people, workspaces, storage and budget. And how the development team, which runs Meadas, charges for it. For who decides about it, and for developers.
**A proposal of January 2027. Nothing of it is built yet.** All names, numbers and **prices** in the pictures are invented.

Contents: [In short](#in-short) · [Why](#why) · [Who can do what](#who-can-do-what) · [Subscriptions](#subscriptions) · [Join](#join-a-team) · [Workspaces](#workspaces) · [What it costs](#what-a-month-costs) · [Charging](#how-the-development-team-charges) ·
[AI](#tokens-of-the-ai) · [Storage](#storage) · [Administrators](#what-administrators-see) · [Leaving](#when-somebody-leaves) · [Steps](#steps-to-build-it) · [Data](#the-data) · [Not chosen](#what-was-not-chosen) · [To decide](#to-decide)

## In short

![The development team, three teams, and people without a team](pictures/teams-overview.png)

- **Everybody has a subscription:** **Free**, **Covered by a team**, or an **Own subscription**.
- **A team has a budget for everything:** the subscriptions of its people, the AI, the storage and the services of the development team.
- **The development team charges each month.** It makes the price list, and Meadas calculates what each team owes. Finance gets a file.
- **A team owns what people work on together:** workspaces with their recordings, DBC files, checks and knowledge. They stay when a person leaves.
- **A team has managers.** They answer who wants to join, and accept what the development team wants to charge for a service.

## Why

| Today | With teams |
|---|---|
| A workspace belongs to one person, and uses the storage of this person | It belongs to the team |
| Administrators answer all requests | The managers of the team do |
| One token of the server for all, or an own token for each person | Also a token for a team |
| One limit of tokens for a day, the same for everybody (`AI_DAY_TOKENS`) | A budget for each team, and a limit of AI for each person in it |
| The report counts tokens | It counts money: subscriptions, AI, storage and services, for each team and its cost center |
| Whoever runs Meadas pays for the server, the AI and the development | Who uses it pays a part |

## Who can do what

| Role | Who | Can do |
|---|---|---|
| **Visitor** | Has the free subscription | As today: one own workspace with 5 GB, and what others share. No AI |
| **Member** | Is in a team, or has an own subscription | Share and keep recordings, make access keys, ask the AI. In a team also work in its workspaces, and create new ones |
| **Manager** | Of a team | Also add and remove people, answer requests, accept services, change every workspace of the team, and choose the limit of AI for each person |
| **Administrator** | The development team | Create teams, name managers, give budgets and storage, make the price list, and charge |

- A person can be in **several teams**, and be a manager in one and a member in another.
- A team always has **at least one manager**. The last one cannot leave before there is another one.
- Somebody from **another team** does not have to join to help: a workspace can be shared with single people, as today, and then also with a whole other team.

![The page of a team, as its manager sees it](pictures/teams-team.png)

Members see the same page without the requests, the settings and the cost of others.

## Subscriptions

![The three subscriptions](pictures/teams-plans.png)

| Subscription | For | Who pays |
|---|---|---|
| **Free** | Looking at what others share, and a few own files | Nobody |
| **Covered by a team** | Who works with others. The usual way | The budget of the team, for each person and month |
| **Own subscription** | Who works alone, or whose team is not in Meadas | The cost center of the person |

- **One person, one subscription.** Who is in several teams is paid by the first one. The person can choose another one of them, when its manager agrees.
- **An own subscription ends by itself** when the person joins a team. The month that has begun is still paid, and the team pays from the next one on.
- **A month is a whole one:** who joins in the middle is paid for this month. Who leaves costs nothing from the next month on.
- **The cost center** of an own subscription has to be confirmed by the person who is responsible for it. Until then, the person stays with the free one.
- **When a subscription ends, nothing is deleted.** Everything can still be opened and downloaded, but nothing new can be uploaded above 5 GB. It is the rule of today for a member who becomes a visitor.

## Join a team

![Ask a team to join](pictures/teams-join.png)

1. Under **Your subscription**, the person clicks **Join a team**, chooses the team and says what for.
2. All managers of the team get a notification, and an e-mail if the server sends some. The first answer counts.
3. The person is a member at once, or reads why not, and can ask again.

A manager can also add people who have signed in before. There is no need to ask then.

## Workspaces

![The workspaces, in the order of the teams](pictures/teams-workspaces.png)

- **Each workspace belongs to a team or to a person.** A person has exactly one, **My workspace**, which is private. All others belong to a team.
- Who creates one chooses the team, and who can open it: **Whole team** (to edit or only to view), or **Chosen people**.
- **Managers can open every workspace of their team,** also those for chosen people. Else nobody could help when the only person who has access is away. The window where people are chosen says so.
- A workspace can move to another team when a manager of both, or an administrator, does it.

## What a month costs

| Part | How it is calculated | In the example of Brake systems |
|---|---|---|
| **Subscriptions** | People × price | 6 × €25 = €150.00 |
| **AI** | What was used, without what is in the subscriptions | €312.40 − 6 × €10 = €252.40 |
| **Storage** | The same, with the highest day of the month | 640 GB − 6 × 100 GB = 40 GB, × €0.10 = €4.00 |
| **Services** | Each amount that a manager has accepted | €200.00 |
| **Together** | | **€606.40** of a budget of €800 |

- **The AI and the storage in the subscriptions are for the whole team together.** Who uses little leaves more for the others.
- **At 80% of the budget**, the managers get a notification. The page also says what the month will cost if it goes on like this.
- **At 100%**, nothing new that costs more can begin: no question to the AI, no upload above the storage that is paid, no service and no new person. **Everybody can go on working** with what is there, and the subscriptions go on.
- The budget is for a calendar month, and what is left does not go into the next one.

## How the development team charges

![What everybody owes](pictures/teams-administration.png)

```mermaid
flowchart LR
  use[The month runs.<br>Meadas counts] --> ready[It ends. Each manager<br>sees the statement]
  ready --> days{An objection<br>within 5 working days?}
  days -->|yes| fix[The development team<br>answers or corrects it]
  fix --> charge
  days -->|no| charge[Charge the month]
  charge --> file[File for finance:<br>cost center and amount]
```

- **A statement does not change any more** when it was charged. A mistake that is found later is a line in the next month, with its reason.
- **Services** are for work that is not in the subscription, such as a new decoder, an import or a training. The development team enters the text and the amount. It only counts after a manager of the team has accepted it. A service can belong to a
  request in the **Feedback**, so everybody knows what it was for.
- **Meadas moves no money.** It writes a CSV file with the month, the cost center, the part and the amount. Finance books it between the cost centers.

![The price list](pictures/teams-prices.png)

- **The development team chooses all prices.** They can cover the bill of the AI, the server, and the work on Meadas.
- **New prices begin with a month**, and all managers hear about them before. Only the prices of AI models count at once, because the providers change them at any time. What is counted already stays.
- **Prices of 0** switch a part off. With all at 0, Meadas costs nothing and shows no prices, as today.

## Tokens of the AI

**Who pays** for a question:

```mermaid
flowchart TD
  q[Question about a recording] --> own{Has the person chosen<br>an own token?}
  own -->|yes| me[The person, at the provider.<br>Not in Meadas]
  own -->|no| in{In the team of<br>this workspace?}
  in -->|yes| team[This team]
  in -->|no| mine[Who pays the subscription<br>of the person]
  team --> left{Something left of the limit of<br>the person and the budget?}
  mine --> left
  left -->|yes| ask[Ask the AI, and count the cost]
  left -->|no| more[Ask for more, or use an own token]
```

- **The token:** usually the one of the server. The development team pays its bill, and charges the teams by the price list.
- **A team with its own contract** for an AI can enter its own token. Then its questions are counted but not charged. Administrators still decide which AIs there are (`AI_PROVIDERS`).
- **How a token of a team is kept:** encrypted with a key from `TOKEN_KEY`, as the tokens for Jira today. Nobody can read it in the tool again, only its last 4 letters. But who controls the server could decrypt it.
- **A model without a price** can only be used with an own token. Else nobody would notice that it costs something.
- **A question that runs is finished,** so a team can get a bit over its budget. The assistant keeps what it has found, and goes on when there is more.
- **The bill of the provider can be different,** for example with a discount for repeated text. The development team should compare both now and then.

An **own subscription** can use the AI that is in it. For more, the person confirms an amount for the month.

![What somebody in a team sees at the limit](pictures/teams-limit.png)

The person can ask for more with one click. A manager can give what the team still has, and ask the development team for a larger budget.

## Storage

- **A team has one limit** for all its workspaces. Administrators choose it, and managers get a notification at 80%. The storage in the subscriptions is paid already, and what is used above it is [charged](#what-a-month-costs).
- **How long recordings stay** is a setting of the team: 14 days after they were last opened, as today, or up to a limit of the server. Recordings with a pin stay, as today.
- **My workspace** has a small limit of its own, which does not count for a team.

## What administrators see

Administrators are the development team. They see what each team costs, but **not its recordings by themselves**.

**Opening the workspaces of others** is possible for administrators today, and nobody is told. With teams, they would have to write a **reason**. The managers of the team get a notification, and it is in the **activity**.

**Activity** is a new list: who has opened as an administrator, downloaded, shared, moved or deleted something, and who has changed people, tokens, prices and budgets, or accepted a service. Managers see it for their team. It is kept for 400 days, as the
other numbers. It never has the text of a question to the AI.

## When somebody leaves

| What | What happens |
|---|---|
| Leaves the **team** | Loses the workspaces of the team at once. The recordings stay. Access keys of this person for these workspaces stop |
| Leaves the **company** | An administrator clicks **Switch off**: signed out everywhere, all access keys stop, out of all teams, and the subscription ends with the month. **My workspace** can be given to somebody, or is deleted after 30 days |
| Was the **last manager** | An administrator has to name another one first |

Meadas does not know by itself who has left the company. It could ask Microsoft Entra, but this needs a permission from IT, see [To decide](#to-decide).

## Steps to build it

Each step can be used alone, and has its manual, pictures and tests.

| Step | What | Good for |
|---|---|---|
| **1. Teams** | Teams, managers, requests, workspaces and storage of a team. Who is in a team is a member | Nothing depends on one person any more |
| **2. Costs** | The price list, subscriptions, AI in money, budgets, limits, and asking for more. Everybody sees the cost, but nothing is charged yet | The prices can be tried for some months before they count |
| **3. Charging** | Statements, objections, services, and the file for finance | The development team gets its budget |
| **4. Control** | Activity, switching people off, a reason for opening as an administrator | Answers for IT security and data protection |
| **5. Comfort** | Templates for new workspaces, groups of Entra, knowledge for the whole team, and a view of many recordings over time | Less work for teams that grow |

There is no old data to keep yet, so the tables go into the first migration. A small group without teams notices little: the server begins with one team, and the first administrator is its manager.

## The data

| Table | What changes |
|---|---|
| `teams` (new) | Name, what it is for, cost center, limit of storage, days that recordings stay, budget, limit of AI for each person, token (encrypted) |
| `team_members` (new) | Person, team, role |
| `team_requests` (new, instead of `membership_requests`) | Who asks to join or for more budget, why, and the answer |
| `workspaces` | `team_id` **or** `owner_id`, and the database checks that it is exactly one. Also who in the team can open it |
| `subscriptions` (new) | Person, kind, the team or the cost center that pays, from and until when |
| `prices` (new) | What, how much, and from when on. Also the AI models |
| `services` (new) | Team, text, amount, who has accepted it and when, and the request in the feedback |
| `statements` (new) | Team or person, month, each line with its number and price, and the state: open, ready, charged. A charged one never changes |
| `ai_usage_days` | Also the team and the cost |
| `activity` (new) | Who, what, when, and in which team |
| `users` | `role` only says if somebody is an administrator |

- **Access stays in one place:** `Access` in `backend/app/services/workspaces.py`. It gets the teams as one more reason to open a workspace, so all else that asks it stays as it is.
- **Features stay in one place too:** `backend/app/services/roles.py` asks if somebody is in a team.
- About 20 files of the backend use the owner of a workspace today. They are looked at one by one, because `owner_id` can then be empty.
- **Money is stored in cents and smaller parts as whole numbers,** never as a decimal number of the computer, because their sums would have small errors. A statement rounds each line to cents, and adds the rounded ones.
- **Two questions at the same moment** could both begin with the last euro. This is accepted, as with `AI_DAY_TOKENS` today. Each can only go over by itself.

## What was not chosen

| Idea | Why not |
|---|---|
| **Several companies on one server** | Needs several sign-ins, strictly separated data, and real bills with taxes. Teams do not stand in its way, but it is another project |
| Teams inside of teams | Rules that come from above are hard to understand. A cost center is enough to add teams up |
| A role **Guest** with an end date | Guests cannot sign in, only people of the company. Who helps another team gets a shared workspace |
| Payments in Meadas, for example with a credit card | Inside a company, money goes from one cost center to another. A CSV file for finance is enough |
| Only a price for tokens | The AI is one part of the cost. Who uses only the graph would pay nothing for the server and the development |
| Only one price for a person, with everything in it | Simple, but who asks the AI all day would cost the same as who never does. The price list can still do it: a high price, and much AI in it |
| A budget in tokens | Nobody can compare it with a bill, and the same number costs very different amounts with two models |
| Moving unused budget to the next month | Makes the numbers hard to explain. An administrator can raise the budget for a month |

## To decide

| Question | Proposal |
|---|---|
| **How high are the prices?** | The development team decides. Step 2 shows for some months what each team would pay, before anything is charged |
| Is there an **own subscription** at all? | Yes, for who has no team. Without it, everything is simpler: a team, or free |
| Who pays for somebody in **several teams**? | The first team |
| What happens at **100% of the budget**? | Nothing new that costs more can begin. The work with what is there goes on |
| May managers see what **each person** has used? | Yes, as numbers and never as questions. In some countries the works council has to agree, so a setting can hide the names |
| Do administrators need a **reason** to open a workspace? | Yes |
| Should people come into teams **by their group in Entra**? | Later, in step 5. IT has to allow it |
| Which **currency**? | One for the whole server, in the settings |
