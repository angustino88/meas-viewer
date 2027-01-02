# Design: teams inside one company

How the teams of a company can use one Meadas: each with its own people, workspaces and cost center. And how the development team, which runs Meadas, sends them a bill every month. For who decides about it, and for developers.
**A design of January 2027. [Steps 1 to 3](#steps-to-build-it) are built:** teams, tokens, costs and the monthly bill. All names, numbers and **prices** in the pictures are invented.

Contents: [In short](#in-short) · [Why](#why) · [Who can do what](#who-can-do-what) · [Free or in a team](#free-or-in-a-team) · [Create a team](#create-a-team) · [Join a team](#join-a-team) · [Proxy](#a-proxy-for-a-manager) · [Workspaces](#workspaces) · [Token of the AI](#which-token-the-ai-uses) ·
[What it costs](#what-a-month-costs) · [Monthly bill](#the-monthly-bill) · [Storage](#storage) · [Administrators](#what-administrators-see) · [Leaving](#when-somebody-leaves) · [Steps](#steps-to-build-it) · [Data](#the-data) · [Not chosen](#what-was-not-chosen) · [To decide](#to-decide)

## In short

![The administrators, three teams with their managers, proxies and members, and everyone without a team](pictures/teams-overview.png)

- **Everybody is free or in a team.** There is nothing else. Who works alone can create a team of one person.
- **A person is in one team at a time.**
- **A team has a name and a cost center.** Its managers can change both. A manager who is away has a **proxy** who answers requests.
- **A team uses personal tokens, a Team token or the Meadas token for the AI.** Only the Meadas token is billed.
- **Each team gets one bill a month**, to its cost center.
- **A team owns what people work on together:** workspaces with their recordings, DBC files, checks and knowledge. They stay when a person leaves.

## Why

| Today | With teams |
|---|---|
| A workspace belongs to one person, and uses the storage of this person | It belongs to the team |
| Administrators answer all requests | The managers of the team do |
| One token of the server for all, or an own token for each person | Also a token for a team |
| One limit of tokens for a day, the same for everybody (`AI_DAY_TOKENS`) | The most that a month may cost, for the team and for each person in it |
| The report counts tokens | There is a bill in money, for each team and its cost center |
| Whoever runs Meadas pays for the server, the AI and the development | Who uses it pays a part |

## Who can do what

| Role | Who | Can do |
|---|---|---|
| **Visitor** | Is in no team | As today: one own workspace with 5 GB, and what others share. No AI |
| **Member** | Is in a team | Work in the workspaces of the team and create new ones, share and keep recordings, make access keys, ask the AI |
| **Manager** | Of a team | Also change the name, the cost center, the token and the limits, add and remove people, answer requests, accept services, read the bills, and open every workspace of the team |
| **Proxy** | A member, chosen by a manager for some time | Also [answer requests](#a-proxy-for-a-manager) for this manager, and nothing else |
| **Administrator** | The development team | Confirm new teams, make the price list, charge the bills, and choose how much storage a team can have |

A team always has **at least one manager**. The last one cannot leave before there is another one.

![The page of a team, as its manager sees it](pictures/teams-team.png)

Members see the same page without the requests, the settings, the bills and the cost of others.

## Free or in a team

![Free, or in a team](pictures/teams-plans.png)

- **Free** is for looking at what others share, and for a few own files.
- **In a team**, the team pays for each person and month. The person pays nothing.
- **When somebody is in no team any more, nothing is deleted.** Everything in **My workspace** can still be opened and downloaded, but nothing new can be uploaded above 5 GB. It is the rule of today for a member who becomes a visitor.

## Create a team

![Create a team](pictures/teams-create.png)

1. Everybody who is in no team can create one. The **name** and the **cost center** have to be there.
2. The development team confirms it with one click, because from then on it costs something. Until then, the person stays free.
3. Who has created the team is its first manager, and adds the others.

**Later, a manager can change everything** in the settings of the team:

| What | What happens |
|---|---|
| **Name** | Counts at once, everywhere. Bills that are charged keep the old one |
| **Cost center** | Counts at once, for the month that runs and for bills that are not charged yet. Charged bills keep the old one. The development team gets a notification, and the page of the bills says who has changed it and when |
| **Token of the AI**, most that a month may cost | Count from the next question on |

## Join a team

![Ask a team to join](pictures/teams-join.png)

1. Under **Your subscription**, the person clicks **Join a team**, chooses the team and says what for.
2. All managers of the team, and their [proxies](#a-proxy-for-a-manager), get a notification, and an e-mail if the server sends some. The first answer counts.
3. The person is a member at once, or reads why not, and can ask again.

A manager can also add people who have signed in before and are in no team. There is no need to ask then.

**To change the team**, the person asks the new one. With its yes, the person leaves the old team by itself, and its managers get a notification. **Nobody is paid twice:** the old team pays for the month that has begun, and the new one from the next month on.

## A proxy for a manager

![Choose a proxy](pictures/teams-proxy.png)

When a manager is on holiday or ill, requests should not wait. So each manager can choose a **proxy**, a member of the same team, **from and until** a day. Without a last day, it goes on until the manager ends it.

- **A proxy answers all that is under To answer:** who wants to join, who needs more AI, and services. The most that a month may cost still counts.
- **A proxy changes nothing else:** not the name, the cost center, the token, the limits or roles. A proxy does not see the bills, and opens no workspaces for chosen people.
- **Nobody answers an own request.** A manager does it, or the proxy of another manager.
- **Everybody can see who has answered:** "Bob Example, for Ann Example". The manager gets a notification of each answer.
- **It ends by itself** after the last day, when the proxy leaves the team, or when the manager is not a manager any more. A proxy cannot choose another proxy.
- **Forgotten before the holiday?** Another manager of the team, or an administrator, can choose the proxy too.

A proxy is not a manager: the team still needs at least one.

## Workspaces

![The workspaces of the team, and what others share](pictures/teams-workspaces.png)

- **Each workspace belongs to a team or to a person.** A person has exactly one, **My workspace**, which is private. All others belong to the team.
- Who creates one chooses who can open it: **Whole team** (to edit or only to view), or **Chosen people**.
- **Somebody from another team** can help without changing the team: a workspace can be shared with single people of the company, as today. They find it under **Shared with me**.
- **Managers can open every workspace of their team,** also those for chosen people. Else nobody could help when the only person who has access is away. The window where people are chosen says so.
- An administrator can move a workspace to another team, when the managers of both want it.

## Which token the AI uses

A team chooses one of three ways:

| Way | For | On the bill of Meadas |
|---|---|---|
| **Token of the team** | The team has its own contract with an AI. A manager enters the token once, for everybody | No |
| **Own tokens of the members** | Each person has one, as today | No |
| **Token of Meadas** | The team has none | **Yes**, each question, by the [price list](#what-a-month-costs) |

```mermaid
flowchart TD
  q[A member asks the AI] --> own{Has this person<br>entered an own token?}
  own -->|yes| me[Own token.<br>Not on the bill]
  own -->|no| way{What has the<br>team chosen?}
  way -->|Token of the team| team[Token of the team.<br>Not on the bill]
  way -->|Token of Meadas| left{Under the limits<br>of the month?}
  way -->|Own tokens| enter[Enter an own token first]
  left -->|yes| ask[Ask, and put it on<br>the bill of the team]
  left -->|no| more[Ask for more,<br>or use an own token]
```

- **An own token always comes first,** whatever the team has chosen.
- **The team of the person pays,** also for a question in a workspace that another team has shared.
- **Meadas never changes to its own token by itself.** When the token of a team has ended, people read that, and the managers get a notification. Else there would be a bill that nobody has wanted.
- **How a token of a team is kept:** encrypted with a key from `TOKEN_KEY`, as the tokens for Jira today. Nobody can read it in the tool again, only its last 4 letters. But who controls the server could decrypt it. An own token is kept as today, only until its owner signs out.
- Administrators still decide which AIs there are (`AI_PROVIDERS`).

**With the token of Meadas, there are two limits:** for the team, and for each person in it. Who has reached the own one can ask for more with one click:

![What somebody sees at the limit](pictures/teams-limit.png)

A question that runs is finished, so a team can get a bit over its limit. The assistant keeps what it has found, and goes on when there is more.

## What a month costs

![The four parts of the costs, the three tokens, and the way of a bill](pictures/teams-costs.png)

| Part | How it is calculated | In the example of Brake systems |
|---|---|---|
| **Subscriptions** | People × price | 6 × €25 = €150.00 |
| **AI** | Only with the token of Meadas: what was used × price of the model | €312.40 |
| **Storage** | What is more than in the subscriptions, on the highest day of the month | 640 GB − 6 × 100 GB = 40 GB, × €0.10 = €4.00 |
| **Services** | Each amount that a manager has accepted | €200.00 |
| **Together** | | **€666.40**, and at most €900 |

- **Services** are for work that is not in the subscription, such as a new decoder, an import or a training. The development team enters the text and the amount. It only counts after a manager of the team has accepted it. A service can belong to a request in the
  **Feedback**, so everybody knows what it was for.
- **A month is a whole one:** who joins in the middle is paid for this month. Who leaves costs nothing from the next month on.
- **A manager chooses the most that a month may cost.** At 80%, the managers get a notification. At 100%, nothing new that costs more can begin: no question with the token of Meadas, no upload above the storage that is paid, no service and no new person.
  **Everybody can go on working** with what is there.

![The price list](pictures/teams-prices.png)

- **The development team chooses all prices.** They can cover the bill of the AI, the server, and the work on Meadas. Everybody can read the list.
- **New prices begin with a month**, and all managers hear about them before. Only the prices of AI models count at once, because the providers change them at any time. What is counted already stays.
- **A model without a price** cannot be used with the token of Meadas. Else nobody would notice that it costs something.
- **With all prices at 0**, Meadas costs nothing and shows no prices, as today.
- **The bill of the provider can be different,** for example with a discount for repeated text. The development team should compare both now and then.

## The monthly bill

![The bill of a team](pictures/teams-bill.png)

```mermaid
flowchart LR
  use[The month runs.<br>Meadas counts] --> ready[On the 1st, each manager<br>gets the bill]
  ready --> days{An objection<br>within 5 working days?}
  days -->|yes| fix[The development team<br>answers or corrects it]
  fix --> charge
  days -->|no| charge[The development team<br>charges the month]
  charge --> file[File for finance:<br>cost center and amount]
```

- **Managers get a notification on the 1st,** and an e-mail if the server sends some. All bills stay on the page of the team, also as CSV.
- **A bill does not change any more** when it was charged. A mistake that is found later is a line in the next month, with its reason.
- **Meadas moves no money.** It writes one CSV file for finance with the month, the team, the cost center, the part and the amount. Finance books it between the cost centers.

The development team sees all teams on one page:

![What all teams owe](pictures/teams-administration.png)

## Storage

- **A team has one limit** for all its workspaces. Administrators choose it, because the disk of the server has an end. Managers get a notification at 80%.
- **How long recordings stay** is a setting of the team: 14 days after they were last opened, as today, or up to a limit of the server. Recordings with a pin stay, as today.
- **My workspace** has a small limit of its own, which is not on the bill.

## What administrators see

Administrators are the development team. They see what each team costs, but **not its recordings by themselves**.

**Opening the workspaces of others** is possible for administrators today, and nobody is told. With teams, they would have to write a **reason**. The managers of the team get a notification, and it is in the **activity**.

**Activity** is a new list: who has opened as an administrator, downloaded, shared, moved or deleted something, and who has changed people, tokens, cost centers, prices and limits, or accepted a service. Managers see it for their team. It is kept for 400 days, as
the other numbers. It never has the text of a question to the AI.

## When somebody leaves

| What | What happens |
|---|---|
| A person leaves the **team** | Loses its workspaces at once. The recordings stay. Access keys of this person for these workspaces stop |
| A person leaves the **company** | An administrator clicks **Switch off**: signed out everywhere, all access keys stop, out of the team. **My workspace** can be given to somebody, or is deleted after 30 days |
| The **last manager** leaves the company | An administrator has to name another one first |
| A **team ends** | A manager closes it. Its workspaces can be downloaded for 30 days, or an administrator moves them to another team. The last bill is for this month |

Meadas does not know by itself who has left the company. It could ask Microsoft Entra, but this needs a permission from IT, see [To decide](#to-decide).

## Steps to build it

Each step can be used alone, and has its manual, pictures and tests. **Steps 1 to 3 are built**, see [Teams](../../README.md#teams) and [Prices and bills](../../README.md#prices-and-bills) in the README. A few things in them are different from the text above:

- **A team can only be closed when it has no workspaces.** An administrator can give them to another team first. So nobody has to wait 30 days, and nothing can be lost by mistake.
- **How long recordings stay** is still the same for everybody. It only changes the cost of a team above its included storage, so a setting for each team can come when somebody needs it.
- **The names of the three tokens** are **Personal token**, **Team token** and **Meadas token**. Until a manager has chosen, members use personal tokens, or the one of Meadas when personal ones are not possible.
- **A personal token does not always come first.** Each member can switch between it and the one of the team, because the own one may have reached its limit.
- **Who changes the team** in a month is on the bill of the first one only.
- **Steps 2 and 3 came together,** so there is no time in which costs are only shown. Until administrators set prices, nothing is billed.

| Step | What | Good for |
|---|---|---|
| **1. Teams** | Create a team with name and cost center, change them, managers and their proxies, joining, workspaces and storage of a team | Nothing depends on one person any more |
| **2. Tokens and costs** | The token of a team, the price list, limits, and asking for more. Managers see what the month costs, but there is no bill yet | The prices can be tried for some months before they count |
| **3. Monthly bill** | Bills, objections, services, and the file for finance | The development team gets its money |
| **4. Control** | Activity, switching people off, a reason for opening as an administrator | Answers for IT security and data protection |
| **5. Comfort** | Templates for new workspaces, groups of Entra, knowledge for the whole team, and a view of many recordings over time | Less work for teams that grow |

There is no old data to keep yet, so the tables go into the first migration.

## The data

| Table | What changes |
|---|---|
| `teams` (new) | Name, what it is for, cost center, state (waits, confirmed, closed), limit of storage, days that recordings stay, most in a month, limit of AI for each person, which token, and the token (encrypted) |
| `team_members` (new) | Person, team, role, from and until when. The database allows only one without an end for each person. The old rows say who pays for which month |
| `team_proxies` (new) | Manager, proxy, from and until when |
| `team_requests` (new, instead of `membership_requests`) | Who asks to join or for more AI, why, the answer, who has given it, and for which manager |
| `workspaces` | `team_id` **or** `owner_id`, and the database checks that it is exactly one. Also who in the team can open it |
| `prices` (new) | What, how much, and from when on. Also the AI models |
| `services` (new) | Team, text, amount, who has accepted it, for which manager and when, and the request in the feedback |
| `bills` (new) | Team, month, the name and cost center of the team, each line with its number and price, and the state: can be checked, charged. A charged one never changes |
| `ai_usage_days` | Also the team, whose token it was, and the cost |
| `activity` (new) | Who, what, when, and in which team |
| `users` | `role` only says if somebody is an administrator |

- **Access stays in one place:** `Access` in `backend/app/services/workspaces.py`. It gets the team as one more reason to open a workspace, so all else that asks it stays as it is.
- **Features stay in one place too:** `backend/app/services/roles.py` asks if somebody is in a team.
- **The token is chosen in one place:** `_access` in `backend/app/llm/ai.py`. It gets the token of the team as a third way.
- About 20 files of the backend use the owner of a workspace today. They are looked at one by one, because `owner_id` can then be empty.
- **Money is stored in cents and smaller parts as whole numbers,** never as a decimal number of the computer, because their sums would have small errors. A bill rounds each line to cents, and adds the rounded ones.
- **Two questions at the same moment** could both begin with the last euro. This is accepted, as with `AI_DAY_TOKENS` today. Each can only go over by itself.

## What was not chosen

| Idea | Why not |
|---|---|
| **An own subscription** for a person without a team | A second way to pay, with its own price, cost center and bill. A team of one person does the same |
| **Several teams for one person** | Somebody would have to decide which one pays, for each person and each question. A shared workspace is enough to help another team |
| **Some AI in the subscription** | Teams with their own token would pay for it too, and never use it |
| **Several companies on one server** | Needs several sign-ins, strictly separated data, and real bills with taxes. Teams do not stand in its way, but it is another project |
| Teams inside of teams | Rules that come from above are hard to understand. A cost center is enough to add teams up |
| A role **Guest** with an end date | Guests cannot sign in, only people of the company. Who helps another team gets a shared workspace |
| Payments in Meadas, for example with a credit card | Inside a company, money goes from one cost center to another. A CSV file for finance is enough |
| Only a price for tokens | Most teams have their own token, so they would pay nothing for the server and the development |
| A limit in tokens | Nobody can compare it with a bill, and the same number costs very different amounts with two models |

## To decide

Decided: one company, free or in a team, one team for each person, a cost center for each team, three ways for the token, and a monthly bill. The development team **confirms each new team** with one click: else everybody could enter any cost center, and use the AI on it. And a manager can choose a **proxy** who answers requests.

| Question | Proposal |
|---|---|
| **How high are the prices?** | The development team decides. Step 2 shows for some months what each team would pay |
| May managers see what **each person** has used? | Yes, as numbers and never as questions. In some countries the works council has to agree, so a setting can hide the names |
| Do administrators need a **reason** to open a workspace? | Yes |
| Should people come into teams **by their group in Entra**? | Later, in step 5. IT has to allow it |
| Which **currency**? | One for the whole server, in the settings |
