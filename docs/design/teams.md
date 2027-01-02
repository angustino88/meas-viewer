# Design: teams inside one company

How several teams of a company can use one Meadas: each with its own people, workspaces, storage, and a token and a budget for the AI. For who decides about it, and for developers.
**A proposal of January 2027. Nothing of it is built yet.** All names and numbers in the pictures are invented.

Contents: [In short](#in-short) · [Why](#why) · [Who can do what](#who-can-do-what) · [Join](#join-a-team) · [Workspaces](#workspaces) · [AI](#tokens-prices-and-budgets) · [Storage](#storage) · [Administrators](#what-administrators-see) ·
[Leaving](#when-somebody-leaves) · [Steps](#steps-to-build-it) · [Data](#the-data) · [Not chosen](#what-was-not-chosen) · [To decide](#to-decide)

## In short

![A company with three teams](pictures/teams-overview.png)

- **A team owns what people work on together:** workspaces with their recordings, DBC files, checks and knowledge. They stay when a person leaves.
- **A team has managers.** They answer who wants to join, so administrators do not have to know everybody.
- **A team pays for its AI,** with a budget for each month. Meadas shows the cost in money, and not only in tokens.
- **One rule for members:** who is in a team is a member, and who is in none is a visitor. The separate membership of today goes away.

## Why

| Today | With teams |
|---|---|
| A workspace belongs to one person, and uses the storage of this person | It belongs to the team |
| Administrators answer all requests | The managers of the team do |
| One token of the server for all, or an own token for each person | Also a token for a team |
| One limit of tokens for a day, the same for everybody (`AI_DAY_TOKENS`) | A budget for each team, and a limit for each person in it |
| The report counts tokens | It counts money too, for each team and its cost center |

## Who can do what

| Role | Where | Can do |
|---|---|---|
| **Visitor** | In no team | As today: one own workspace with 5 GB, and what others share. No AI |
| **Member** | In a team | Work in the workspaces of the team, create new ones, share them, keep recordings, make access keys, ask the AI |
| **Manager** | In a team | Also add and remove people, answer requests, change every workspace of the team, enter its token, and choose the limit for each person |
| **Administrator** | The whole server | Create teams, name managers, give budgets and storage, and enter prices |

- A person can be in **several teams**, and be a manager in one and a member in another.
- A team always has **at least one manager**. The last one cannot leave before there is another one.
- Somebody from **another team** does not have to join to help: a workspace can be shared with single people, as today, and then also with a whole other team.

![The page of a team, as its manager sees it](pictures/teams-team.png)

Members see the same page without the requests, the settings and the cost of others.

## Join a team

![Ask a team to join](pictures/teams-join.png)

1. **Become a member** is now **Join a team**. The person chooses the team and says what for.
2. All managers of the team get a notification, and an e-mail if the server sends some. The first answer counts.
3. The person is a member at once, or reads why not, and can ask again.

A manager can also add people who have signed in before. There is no need to ask then.

## Workspaces

![The workspaces, in the order of the teams](pictures/teams-workspaces.png)

- **Each workspace belongs to a team or to a person.** A person has exactly one, **My workspace**, which is private. All others belong to a team.
- Who creates one chooses the team, and who can open it: **Whole team** (to edit or only to view), or **Chosen people**.
- **Managers can open every workspace of their team,** also those for chosen people. Else nobody could help when the only person who has access is away. The window where people are chosen says so.
- A workspace can move to another team when a manager of both, or an administrator, does it.

## Tokens, prices and budgets

**Who pays** for a question:

```mermaid
flowchart TD
  q[Question about a recording] --> own{Has the person chosen<br>an own token?}
  own -->|yes| me[The person.<br>Not in the budget of a team]
  own -->|no| in{In the team of<br>this workspace?}
  in -->|yes| team[This team]
  in -->|no| mine[The own team of the person.<br>With several, the chosen one]
  team --> left{Something left of the limit of<br>the person and the budget of the team?}
  mine --> left
  left -->|yes| ask[Ask the AI, and count the cost]
  left -->|no| more[Ask for more, or use an own token]
```

- **The token:** a team uses the one of the server, or an own one that a manager enters, for a team with its own contract. Administrators still decide which AIs there are (`AI_PROVIDERS`).
- **How a token of a team is kept:** encrypted with a key from `TOKEN_KEY`, as the tokens for Jira today. Nobody can read it in the tool again, only its last 4 letters. But who controls the server could decrypt it. An own token of a person is
  safer, because only the browser of this person can open it. This is not possible here, because everybody in the team uses it.
- **Prices:** administrators enter what 1 million tokens cost, sent and received. The cost is calculated and stored **at the time of the question**, so a new price does not change the past.
- **A model without a price** can only be used with an own token. Else a budget could not stop it. A model on an own server can cost 0.
- **The budget** is for a calendar month, and what is left does not go into the next one. At 80% the managers get a notification.
- **At 100%** no new question begins. One that runs is finished, so a team can get a bit over its budget. The assistant keeps what it has found, and goes on when there is more.
- **It is an estimate.** The bill of the provider counts, for example with a discount for repeated text. The page says this.

![What somebody sees at the limit](pictures/teams-limit.png)

The person can ask for more with one click. A manager can give what the team still has, and ask an administrator for a larger budget.

## Storage

- **A team has one limit** for all its workspaces. Administrators choose it, and managers get a notification at 80%.
- **How long recordings stay** is a setting of the team: 14 days after they were last opened, as today, or up to a limit of the server. Recordings with a pin stay, as today.
- **My workspace** has a small limit of its own, which does not count for a team.

## What administrators see

![All teams and the prices](pictures/teams-administration.png)

**Costs as CSV** has one line for each team, month and model, with the cost center. So finance can use it without an account in Meadas.

**Opening the workspaces of others** is possible for administrators today, and nobody is told. With teams, they would have to write a **reason**. The managers of the team get a notification, and it is in the **activity**.

**Activity** is a new list: who has opened as an administrator, downloaded, shared, moved or deleted something, and who has changed people, tokens, prices and budgets. Managers see it for their team. It is kept for 400 days, as the other numbers.
It never has the text of a question to the AI.

## When somebody leaves

| What | What happens |
|---|---|
| Leaves the **team** | Loses the workspaces of the team at once. The recordings stay. Access keys of this person for these workspaces stop |
| Leaves the **company** | An administrator clicks **Switch off**: signed out everywhere, all access keys stop, out of all teams. **My workspace** can be given to somebody, or is deleted after 30 days |
| Was the **last manager** | An administrator has to name another one first |

Meadas does not know by itself who has left the company. It could ask Microsoft Entra, but this needs a permission from IT, see [To decide](#to-decide).

## Steps to build it

Each step can be used alone, and has its manual, pictures and tests.

| Step | What | Good for |
|---|---|---|
| **1. Teams** | Teams, managers, requests, workspaces and storage of a team. The membership of today goes away | Nothing depends on one person any more |
| **2. Money** | Tokens of teams, prices, budgets, limits, asking for more, cost on the page of the team and as CSV | Each team knows and controls what it spends |
| **3. Control** | Activity, switching people off, a reason for opening as an administrator | Answers for IT security and data protection |
| **4. Comfort** | Templates for new workspaces, groups of Entra, knowledge for the whole team, and a view of many recordings over time | Less work for teams that grow |

There is no old data to keep yet, so the tables go into the first migration. A small group without teams notices little: the server begins with one team, and the first administrator is its manager.

## The data

| Table | What changes |
|---|---|
| `teams` (new) | Name, what it is for, cost center, limit of storage, days that recordings stay, budget, limit for each person, token (encrypted) |
| `team_members` (new) | Person, team, role |
| `team_requests` (new, instead of `membership_requests`) | Who asks to join or for more budget, why, and the answer |
| `workspaces` | `team_id` **or** `owner_id`, and the database checks that it is exactly one. Also who in the team can open it |
| `ai_prices` (new) | Model, prices, and from when on |
| `ai_usage_days` | Also the team and the cost |
| `activity` (new) | Who, what, when, and in which team |
| `users` | `role` only says if somebody is an administrator |

- **Access stays in one place:** `Access` in `backend/app/services/workspaces.py`. It gets the teams as one more reason to open a workspace, so all else that asks it stays as it is.
- **Features stay in one place too:** `backend/app/services/roles.py` asks if somebody is in a team.
- About 20 files of the backend use the owner of a workspace today. They are looked at one by one, because `owner_id` can then be empty.
- **Two questions at the same moment** could both begin with the last euro. This is accepted, as with `AI_DAY_TOKENS` today. Each can only go over by itself.

## What was not chosen

| Idea | Why not |
|---|---|
| **Several companies on one server** | Needs several sign-ins, strictly separated data and real bills. Teams do not stand in its way, but it is another project |
| Teams inside of teams | Rules that come from above are hard to understand. A cost center is enough to add teams up |
| A role **Guest** with an end date | Guests cannot sign in, only people of the company. Who helps another team gets a shared workspace |
| Billing between teams, with payments | Inside a company, a CSV file for finance is enough |
| A budget in tokens | Nobody can compare it with a bill, and the same number costs very different amounts with two models |
| Moving unused budget to the next month | Makes the numbers hard to explain. An administrator can raise the budget for a month |

## To decide

| Question | Proposal |
|---|---|
| May managers see what **each person** has used? | Yes, as numbers and never as questions. In some countries the works council has to agree, so a setting can hide the names |
| Do administrators need a **reason** to open a workspace? | Yes |
| What happens at **100% of the budget**? | It stops. A team can choose a warning only, if an administrator allows it |
| Should people come into teams **by their group in Entra**? | Later, in step 4. IT has to allow it |
| Which **currency**? | One for the whole server, in the settings |
