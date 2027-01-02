---
title: Meadas
subtitle: Measurement Data Analysis System
kind: User manual
---

# About this manual {#about}

**Meadas** shows and checks recordings of vehicles in the browser: MF4 and ByteSoup measurements, and logs of CAN, LIN, FlexRay and Ethernet. You see the signals as curves and the frames as a trace. You can search for events in one recording or in hundreds of them, let the tool look for faults on the bus, and watch the car drive with everything that its sensors saw.

You need a current browser, such as Edge, Chrome or Firefox, and your Microsoft work account. Nothing has to be installed.

**How this manual is made up**

| If you want to | Read |
|---|---|
| See your first curves in five minutes | [First steps](#first-steps) |
| Upload, sort and share recordings | [Recordings and workspaces](#recordings) |
| Watch the video of a recording | [Watch the video](#watch) |
| Analyze a bus log and the file of a control unit together | [Bus log and measurement file together](#two-files) |
| Move a file in time until it fits to another one | [Match the time of two files](#move) |
| Zoom, measure and compare signals | [The graph](#graph), [Values of a signal](#values), [Several recordings](#several) |
| Find something | [Computed signals](#computed), [Events](#events) |
| Keep a view, or give results to others | [Keep and share your work](#keep) |
| Look for a problem together with others | [Work on a recording together](#live), [Go through a comparison together](#database-together) |
| Look at frames and check a bus | [Bus logs and trace](#trace), [Bus health](#bus-health) |
| See trouble codes (DTCs), and read other diagnostics of a tester | [Diagnostics](#diagnostics) |
| See the car, the traffic and the driver assistance | [The vehicle view](#vehicle) |
| Let an AI find signals | [AI suggestions](#ai) |
| Ask why something happened, and collect what your team knows | [The AI Assistant](#assistant), [Knowledge](#knowledge) |
| Report a problem, ask for a feature, or get help | [Feedback](#feedback) |
| Manage people, storage and the feedback of others | [Administration](#administration) |
| Look something up | [Keys](#keys), [Limits](#limits), [Questions and answers](#faq) |

Words in **bold** are written like this on the screen. Keys look like `Ctrl` `K`.

::: note
All recordings, people and numbers in the pictures are invented. You can try everything with the same [sample recordings](#samples): click the folder **Examples** in Meadas.
:::

## What you can open {#formats}

A recording can have up to 10 GB, and a **ZIP** file can hold several of these files. Meadas never changes the recording that you upload: [a changed log](#change) is always a new one. And you can download it again as it was.

| File | What it is | Signals |
|---|---|---|
| **MF4, MDF** | Measurement, for example from CANape or INCA. An MF4 file of a data logger can also have [frames of CAN and LIN](#mf4-frames) | Are in the file. Frames need a DBC or ARXML file |
| **BS, BYTESOUP** | ByteSoup measurement, with the data structures of a software | Are in the file |
| **BLF, ASC** | Log of a bus: CAN, CAN FD, LIN, FlexRay, Ethernet, for example from CANoe or CANalyzer | Need a DBC or ARXML file |
| **DBC, ARXML, KCD, SYM** | Describe the messages and signals: ARXML of many buses of all kinds, the others of CAN. You can also [read and compare](#databases) them | |
| **MP4, M4V, MOV, AVI, MKV, WEBM, WMV, MPG, MPEG** | The [video](#watch) of a recording, from a camera that ran at the same time | |

In a ByteSoup file, each interface is a group in the list of signals, and each number in its data is a signal. The name says where it is, for example `position.lat` or `sensors[0]`. If a part repeats, `m_rest×12` stands for 12 times `m_rest`, and names of more than 512 characters have a `…` in the middle. Point at such a signal to see its whole name. States have numbers without texts, and no signal has a unit, because Meadas does not get them from the file. Arrays with more than 64 values, such as camera pictures, are not shown.

# First steps {#first-steps}

## Sign in {#sign-in}

1. Open the address of Meadas in your browser. You get it from the person who runs the tool.
2. Click **Sign in with Microsoft** and use your work account.

![The start page](login.png)

At the bottom of the page, **Developed by** says who made Meadas, when your administrator has entered this. With many people, the first ones are there.

You stay signed in for 12 hours. Your recordings are private until you share them. Only administrators can also open them.

## Teams {#teams}

Everyone can use Meadas immediately and free of charge. A team offers more:

| Feature | Without a team | With a team |
|---|---|---|
| Storage in [My workspace](#workspaces), which is private | 5 GB | 5 GB |
| Storage of the team, for all its workspaces together | No | 200 GB |
| [Signals](#signal-limit) per graph | 10 | 500 |
| Upload, analyze, compare and export recordings | Yes | Yes |
| Work in shared workspaces | Yes | Yes |
| Team workspaces | No | Yes |
| [Share](#share) workspaces and recordings | No | Yes |
| [Keep](#expiry) recordings permanently | No | Yes |
| [Access keys](#access-keys) for automatic uploads | No | Yes |
| [AI](#ai) suggestions and [AI Assistant](#assistant) | No | Yes |

When your server has [prices](#team-costs), the team pays for its members each month. The note in the window shows the price, and **View the price list** shows all prices. Without a team, Meadas remains free of charge.

You can be a member of one team at a time. The workspaces of a team belong to the team and remain there when a member leaves.

![Without a team, and with a team](team.png)

## Join a team {#join-team}

1. Click **Join a team** on the page with all files. The button is also in the menu behind your name. Then click **Join a team** in the window.
2. Select the team. The list shows what each team does and who its managers are.
3. Enter the **Reason for joining**, and click **Send request**.

![Select a team and send the request](join-team.png)

The managers of the team review your request. The window shows its status.

![A request under review](team-request.png)

- You find the decision behind the [bell](#notifications) and on the page with all files. After approval, all features are available immediately. You do not have to sign in again.
- To withdraw your request, click your name at the top right, **View request**, then **Withdraw request**.
- If your request was declined, you see the reason if the manager has entered one. You can send a new request.
- You can hide the note about teams. It is shown again after one month.

## Create a team {#create-team}

1. Click **Join a team**, then **Create a team**.
2. Enter the name of the team and its cost center. The **Description** helps others find the right team.
3. Click **Create team**.

![A new team with its cost center](create-team.png)

An administrator of Meadas must approve the team. You are then its manager. Add members and create the first workspace.

## The page of your team {#team-page}

Click the name of your team above the list of files. The page shows the storage, the members and the number of workspaces.

![The page of a team, as a manager sees it](team-page.png)

| Role | Permissions |
|---|---|
| **Member** | Work in the workspaces of the team, create new ones, and leave the team |
| **Manager** | Also decide on requests and services, add and remove members, assign roles, manage all workspaces of the team, change its settings, and view its costs and bills |

**As a manager:**

- **Pending requests** lists requests to join, requests for an [additional AI budget](#ai-limit), and [services](#team-services) of the development team. Click **Approve** or **Decline**. You can enter a reason for declining, which is visible to the requester. **Show request history**, at the end of the page, lists earlier requests and who has decided on them.
- To add a person yourself, enter a part of the name, and click the person in the list. This works for people without a team. Members of other teams must request to join. Your approval ends their current membership.
- Select **Manager** or **Member** next to a name. A team can have several managers, and always has at least one.
- The cross at the end of a row removes the person. All recordings remain with the team.

**To change to another team**, click **Join another team**. You remain in your team until the new team approves your request. **Leave team** ends your membership immediately. **My workspace** is not affected in either case.

## The name and the cost center {#team-settings}

A manager can change them at any time.

1. Open the page of the team, and click **Settings**.
2. Change the **Name**, the **Cost center** or the **Description** under **General**.
3. Click **Save**.

- Changes take effect immediately, also on bills that have not been charged. Administrators are notified when the cost center changes.
- **Change history** shows who changed the name, the cost center, the AI token or a limit, and when.
- **Close team** ends all memberships. The team must not have any workspaces. Delete them first, or ask an administrator to transfer them to another team.

![Who changed the settings of a team, and when](team-settings.png)

## The AI token of your team {#team-token}

A manager selects which token the members use for the [AI](#ai-token).

1. On the page of the team, click **Settings**, then **AI token**.
2. Select one of the three options.
3. For a **Team token**, select the **AI** and enter the **Token**. The **Model** is optional.
4. Click **Save**. Meadas tests a team token with a short question before it is saved.

![The three options, with a token for the whole team](team-token.png)

| Option | Use it when | Costs |
|---|---|---|
| **Personal tokens** | Each member has a token, or uses [GitHub Copilot](#ai-copilot) | Not billed by Meadas |
| **Team token** | Your team has a contract with an AI provider | Not billed by Meadas |
| **Meadas token** | Your team has no token | Each question is on the [bill](#team-bills) of your team |

- Members can always use a [personal token](#ai-token) instead.
- A team token is stored encrypted. Meadas only shows its last characters, and nobody can read it there. A person who controls the server could decrypt it.
- When the AI provider refuses the team token, for example because it has expired, the managers are notified. Meadas does not change to another token by itself, so there are no unexpected costs.
- An option can be unavailable. The reason is then shown next to it.

## What your team costs {#team-costs}

When your server has prices, managers see the costs of the current month on the page of the team.

![The costs of a month, and the bills](team-costs.png)

- **Cost this month** shows the total, the monthly limit and a **Forecast**.
- **Costs** lists each item with its calculation: **Subscriptions**, **AI**, **Storage** and **Services**.
- **AI costs per day** shows the questions with the **Meadas token**. Point at a column to see its value.
- **AI this month**, in the list of members, shows the amount and the limit of each person. Nobody can see what a person has asked.

**Price list** shows all prices and how they are calculated. Members find it on the page of the team under **View the price list**.

![The price list](price-list.png)

| Item | Calculation |
|---|---|
| **Subscription** | For each person who is in the team during the month, also for a part of it. A person who changes the team is billed to the first team of this month |
| **Additional storage** | The day with the highest usage, above the storage that the subscriptions include |
| **AI with the Meadas token** | The tokens of each question, at the price of the model at that time |
| **Services** | The amount that a manager has approved |

New prices always begin with a month. Managers are notified in advance. Prices of AI models can change at any time, but never for questions that have already been asked.

## Limits {#team-limits}

A manager can limit the costs of a month.

1. On the page of the team, click **Settings**, then **Limits**.
2. Enter the **Monthly limit of the team**, the **AI limit per person and month**, or both. An empty field means that there is no limit.
3. Click **Save**.

![The limits of a team](team-limits.png)

- Managers are notified at 80% and at 100% of the monthly limit.
- At 100%, nothing new can cause costs until the next month: questions with the **Meadas token**, uploads that need additional storage, new members and services are blocked. All existing recordings remain available, and personal tokens and team tokens still work.
- A question that has already started is completed. The total can therefore be slightly above the limit.

## Services {#team-services}

The development team can offer work that the subscription does not include, for example an import or a training. The offer is listed under **Pending requests** with its price. If it belongs to your [feedback](#feedback), the number is a link.

Click **Approve** to order the service, or **Decline**. Only approved services are billed, once, in the month of the approval. A **Credit** reduces the costs and does not need an approval.

## The monthly bill {#team-bills}

On the first day of each month, the managers receive the bill for the month before. All bills are listed on the page of the team.

1. Under **Bills**, click **View** next to a month.
2. Check the items.
3. If an item is incorrect, describe the reason under **Objection**, and click **Submit objection**. This is possible for five working days.

![A bill, and an objection to it](team-bill.png)

- The administrators respond to each objection, and correct the bill if necessary. You are notified.
- A bill is not charged before all objections have a response.
- Afterwards, the administrators charge the bill to your cost center. A charged bill does not change any more.
- **Save as CSV** saves one bill, or all bills of the team.

Meadas does not transfer any money. Your finance department books the amounts between the cost centers.

## A proxy for a manager {#team-proxy}

A manager who is absent can assign a member as proxy.

1. On the page of the team, click **Assign proxy** in your row.
2. Select the person and the first day. The last day is optional.
3. Click **Save**.

![A manager assigns a proxy](team-proxy.png)

- A proxy can decide on requests to join the team, on requests for an additional AI budget, and on services. **Not permitted** in the window lists what is reserved for managers.
- The proxy and the other managers are notified. You are notified about each decision.
- Another manager can also assign a proxy for you.
- The proxy ends automatically after the last day. **Remove proxy** ends it earlier.

## How many signals you see without a team {#signal-limit}

Below the list of signals, you see how many signals you have in the graph, for example **8 of 10 signals**. In a team, there is no such line.

![The number of signals below the list, and signals that are locked](signal-limit.png)

- When you add more, a window tells you about the limit, and nothing is added. Remove a signal to add another one.
- A display, a link or a session of somebody else can have more signals. You see the first ones. The others have a lock in the legend. Remove a signal to see the next one.
- **Statistics**, **Table** and **Export** only use the signals that you see. The search, **Trace**, **Events** and **Vehicle** work without this limit.

## Notifications and your account {#notifications}

The **bell** at the top right of every page has a number when there is something new for you. Click it to read what it is, and click a line to go there.

![What is behind the bell](notifications.png)

You hear when

- somebody shares a workspace with you,
- somebody asks for access to a workspace that you can share,
- somebody wants to join your team or needs more AI budget, or the development team offers a service, if you are a manager or a proxy,
- your team has a new bill, new prices apply soon, your team reaches 80% or 100% of its monthly limit, or more than 80% of its storage is used, if you are a manager,
- your request for a team has an answer, or something changes for you in your team,
- your [feedback](#feedback-requests) has an answer or another state,
- a part of the server [does not work](#server-state), if you are an administrator.

**Mark all as read** takes the number away.

Click your **name** next to the bell for your account:

![Your account](account.png)

- You see how much of the storage of your team and of **My workspace** is used. **Open team** shows its [page](#team-page).
- Next to **AI**, you see with which [token](#ai-token) the AI is asked. With the **Meadas token**, a bar shows how much of your [limit](#ai-limit) you have used. If you have used a personal token, you see [how many tokens](#token-usage) it has used. **Enter** or **Change** lets you select another token. This is only there in a team, and when your administrator has connected an AI.
- Next to **My tokens**, you see how many tokens you have entered for [Jira, GitHub and Bitbucket](#my-tokens). This is only there when your administrator has allowed one of these servers.
- Below **E-mails to**, choose about what you want to get e-mails. This is only there when your server sends e-mails. You only get one when you have not read the notification in the tool within a minute, and at most one in an hour about the same thing. The subject of each e-mail starts with `[MEADAS]`.
- **About Meadas** names everybody who made the tool, says which **Version** it is, and opens this manual. The version is the day and time when it was built. This is only there when your administrator has entered who made it.
- **Sign out** ends your work on this PC. Your open files and displays are kept, but not your personal token for the AI. Of [your other tokens](#my-tokens), only those stay that you keep for all your browsers.

![Who made Meadas, and which version it is](about.png)

Click **Meadas** at the top left of a page to go back to all files, at the start of your workspace. **All files** goes back to the folder that was open. In a recording there is only **All files**.

The tab of your browser says what is open: first **Meadas**, and then the name of the recording, the folder or the page. At the start of **My workspace** it says **Meadas: Measurement Data Analysis System**. This helps when you have several tabs, and in the history of the browser.

## Your first curves in five minutes {#tour}

1. **Upload.** Drop a recording anywhere on the page, or click **Upload**. The list shows how far it is.
2. **Open.** When the status is **Ready**, click the name of the file.
3. **Only for BLF and ASC, and MF4 with frames:** click **Attach file** above the list of signals and choose the DBC or ARXML file. If a file of the library fits already, click **Attach** beside it instead. Later recordings with the same messages get the same file by themselves.
4. **Draw.** Double-click a signal in the list on the left. Double-click some more: each one gets its own lane.
5. **Zoom.** Turn the mouse wheel over the curves to change the time, or draw a rectangle around what you want to see. `F` fits everything again.
6. **Measure.** Drag the line **P1**: the legend shows the values there. Click **2 probes** and drag the lines **P1** and **P2** for the values at both, and the difference.
7. **Go back** with the arrow at the top left. When you open the recording again, on any PC, it looks as you left it.

![A recording with four signals, two probes and the statistics between them](graph.png)

| Part of the window | What it is for |
|---|---|
| Left | All signals of the recording. Search, then double-click one to draw it |
| Top | The tabs with your open files. Below them **Find**, **Compare**, **Collaborate**, **Displays**, **Export**, **Import** and **Guide** |
| Toolbar | Zoom, lanes, probes, the [grid](#grid) and [hexadecimal numbers](#hex). On the right, a bookmark, a picture and a video |
| Middle | The legend with the values at the probes, the curves, and the overview of the whole recording |
| Player | Below the overview: the play button with its speed, one sample back or on, and the times of the probes |
| Below | Panels, one at a time. What belongs together is next to each other: **Trace**, **Bus health** and **Diagnostics** (only for logs), then **Statistics**, **Table**, **Events** and **Bookmarks**, then **Histogram**, **Spectrum** and **XY plot**, then **Vehicle** and **Video**, and **AI Assistant** |

## Help in the tool {#help}

- **Guide**, at the top right or with `Shift` `F1`, explains the most common tasks step by step, with pictures.
- **Manual**, at the top right of the list of files, opens this manual in a new tab. **More in the manual** in the guide goes to the chapter about the task. Search it at the top left, or save it with **Print or save as PDF**.
- **Feedback**, at the top of every page, asks the administrators for help, and tells them what is wrong or missing. See [Feedback](#feedback).
- `Ctrl` `K` finds every command and every signal by its name.
- `F1` lists all keys. When you point at a button, you see its name and its key.

![The guide in the tool](guide.png)

![The manual in the tool, with the results of a search](manual.png)

## What the colors mean {#colors}

| Color | Meaning | For example |
|---|---|---|
| **Teal** | The main button of a page or a window, your initials and news, and what is switched on, chosen, or on its way | **Upload**, the number at the bell, **Lanes** or **One lane** in the toolbar, the pin of a recording that is kept, the bar of an upload |
| **Violet** | The offer to be in a [team](#teams) | The card **You are not a member of a team** |
| **Green** | Ready, or without a problem | **Ready**, **OK** in **Bus health** |
| **Amber** | Look at this | A note about a recording, **You are working independently** |
| **Red** | A problem, or something is deleted | **Wrong in 4 frames**, **Delete** |
| **Red**, with the word **Collaborate** or **Collaborating** | Others work on this now. This is no problem, and you can join | **Collaborating** and a name next to a file |
| Any color of a request in the [feedback](#feedback) | Its state, and what kind of request it is | **Planned**, **New feature** |
| Any color of a **folder** | Only what your team has chosen for it | A folder in the list of files |

Each curve has its own color, and so has each person who [works together](#live) with you. The filled button is the main step, for example **Upload** or **Save**. Buttons without a color do something else when you click them. A color never stands alone: a text or a symbol always says the same.

# Recordings and workspaces {#recordings}

![The folders and recordings of a workspace](files.png)

The list shows for each recording when it was recorded and uploaded, its length and size, what the [automatic checks](#checks) have found, and when it will be deleted. The search field above the list also finds the name of the person who uploaded a file, the ZIP file that it came from, and its folder.

**Rename a recording:** click the pencil in its row, enter the new name, and click **Rename**. The end of the name, such as `.mf4`, stays. **Undo** gives the old name back. You need the right to edit the workspace. Everybody in the workspace sees the new name, and a download has it too. What was saved before with the old name, such as an answer in the archive, keeps the old name.

![A recording gets a new name](rename.png)

To find a recording among many, see [Filter and sort](#filter-files).

**Examples** is always the first folder, in every workspace. It has [sample recordings](#samples) with videos, to try everything before you upload a recording of your own.

## Upload {#upload}

Click **Upload** and choose one or more files, or drop files and whole folders on the page. A folder or ZIP file with the software of a control unit is not a recording: Meadas opens the import for it, see [Debug with the source code](#assistant-code). Two files are sent at the same time, and the others wait. You can work with other recordings meanwhile: the button at the top of every page shows the progress.

![Recordings on their way to the server](upload.png)

| What happens | What to do |
|---|---|
| The connection is lost | Nothing. Meadas waits and goes on by itself |
| You closed the page, or the PC restarted | Press **Continue** in the list and choose the same file again. Only the missing parts are sent. An unfinished upload is kept for 24 hours |
| The same file is there already | Meadas tells you before anything is sent. Choose **Open it** or **Upload anyway** |
| The format is wrong | The file is refused after the first part, not at the end |
| A video waits for its recording | Upload the recording with the same name, see [Watch the video](#watch) |

::: tip
Put large recordings into a **ZIP file** first. They are often much smaller and upload faster. Each recording in the ZIP becomes a recording of its own, videos go to their recordings, and DBC, ARXML, KCD and SYM files in it go to the library of the workspace. A ZIP inside of a ZIP, 7z and RAR files are not unpacked.
:::

## Notes about a recording {#notes}

When something in a file could not be read, the list says for example **Ready, 1 note**. The open recording shows the note in a yellow line at the top: for example, that the file is cut off, or which data is not shown.

![A note about a recording](notes.png)

- The cross at the end of the line hides it. This browser remembers it for this recording.
- A yellow sign next to the name of the file is then still there. Click it to see the note again.

## How long recordings stay {#expiry}

Meadas is not an archive, so **keep your original files**.

- A recording is deleted when nobody has opened it for **14 days**. The column **Deleted on** says when.
- The **pin** in its row keeps it. Only people in a [team](#teams) can set it.
- What you delete yourself can be brought back for **7 days**: with **Undo** right away, or later with **Recently deleted** in the menu with the workspaces.
- The answers of the [assistant](#assistant) stay as text, also when the recording is gone. They are in the [archive](#knowledge-archive). Your [cases](#knowledge-case) stay too.
- **My workspace** has **5 GB**, and all workspaces of a team together have **200 GB**. The bar at the top right shows how much is used where you are.

![Recently deleted recordings can be restored](deleted-files.png)

Your administrator can set other times and sizes.

## Filter and sort {#filter-files}

The line above the list decides which recordings you see, and in which order.

![Recordings of the last 30 days in which the checks have found something, sorted by name](filter-files.png)

| Choose | To see |
|---|---|
| **Type** | Only one type of file, for example **BLF** or **MF4** |
| **Uploaded** or **Recorded**, and a time next to it | Only the files of **Today**, the **Last 7 days**, the **Last 30 days** or the **Last 365 days**. With **Choose dates**, enter the first and the last day. One of them is enough |
| **Checks** | Only recordings in which the [automatic checks](#checks) have found something, or nothing |
| **Sort by** | The order: **Uploaded**, **Recorded**, **File name**, **Type**, **Length** or **Size**. The button next to it changes the direction, for example from **Newest first** to **Oldest first** |

- You can use several filters and the search together. A filter that is on has a teal color, and the number next to it says how many files fit.
- Filters go through all folders of the workspace. When a folder is open, they stay in this folder.
- **Clear filters** shows everything again. Another workspace starts without filters too.
- A click on the name of a column also sorts. Your browser remembers the order.
- The same line is in the windows of **Compare** and of the **+** next to the tabs.

## Work with several recordings {#select}

Tick the recordings in the list. With `Shift`, all up to the last one are ticked. Then you can:

- **Open in tabs:** open all of them at once, each in its own tab with its own signals, see [Files as tabs](#tabs)
- **Open with same signals:** look at them one after the other with the same signals and the same time
- **Move to** a [folder](#folders), or another workspace. Bookmarks, computed signals, DBC files and names of the diagnostics go with them
- **Keep** them, **Check again**, or **Delete** them

![Three recordings are ticked](select-files.png)

In a workspace that you can only view, and in the examples, you can tick recordings too. Then there are only the buttons to open them.

The symbols at the end of a row do the same for one recording. They can also download the original file, and share this one recording with everyone who can sign in, to view only.

## Folders {#folders}

Folders bring order into a workspace, for example one for each test, vehicle or week. Everybody who can open the workspace sees the same folders.

1. Click **New folder** above the list.
2. Enter a **Name**, choose a **Color**, and write **Tags** if you like, with commas between them. Click **Create**.
3. Drag recordings from the list onto the folder. Or tick them, and choose the folder in **Move to**.

![A new folder with a color and two tags](folder.png)

- Click a folder to open it. What you upload now goes into this folder. **All folders** goes back. Drop a recording on this line to take it out of the folder.
- Click a **tag** above the folders to see only the folders and recordings that belong to it. Click it again to see all.
- The search always looks in all folders. It also finds the names and tags of folders. The row of a recording then says in which folder it is.
- The pencil changes the name, the color and the tags. **Delete folder** is there too. The recordings of the folder stay in the workspace.
- When a folder is open, the symbol with the two sheets copies a link to it for your colleagues.
- Put the recordings of one vehicle into one folder, or give their folders the same tags. Then the [AI Assistant](#assistant-steps) compares a recording with these first, and not with other cars.

Folders cannot be in other folders. People who can only view the workspace see the folders, but cannot change them.

## Workspaces {#workspaces}

A workspace holds recordings together with their DBC and ARXML files, displays, checks, and the names of counters and checksums. Make one for each project or vehicle.

- **My workspace** is only for you. Everybody has one, also without a team. It cannot be shared or deleted.
- All others belong to a [team](#teams), and stay there when somebody leaves.

![The menu with the workspaces](workspaces.png)

1. Click the name of the workspace above the list.
2. Choose another one. Those of your team are first, then those that others share with you.
3. Or type a name for a new one, choose who in the team can open it, and click **Create**.

| Option | Access |
|---|---|
| **Whole team can edit** | All members of the team can view and change the content |
| **Whole team can view** | All members of the team can view the content. Only selected people can change it |
| **Selected people** | Only the people that you add |

Managers of the team and the creator of the workspace always have full access.

**New** marks a workspace that somebody has shared with you, until you open it. The name above the list also says how many are new.

## Share a workspace {#share}

Only people in a [team](#teams) can share. Without a team, you can open and use what others share with you.

1. Click **Share** above the list. In a wide window, the button also says who can open the workspace, for example **Whole team**.
2. Choose what your team can do. To add single people, also of other teams, choose **Can view** or **Can edit** below.
3. Type a part of the name of the person, and click the person in the list. The person must have signed in to Meadas once.

To share something from **My workspace**, move the recording to a workspace of your team first.

![Who can open a workspace](share.png)

**With a link.** **Copy link** in the same window gives you the address of the workspace. Under **Link**, you choose what it does:

| Choice | What happens when somebody opens the link |
|---|---|
| **Only people with access** | Others see **Request access** |
| **Anyone who signs in with the link can view** | The person can view the workspace from now on, and is in the list of people |
| **Anyone who signs in with the link can edit** | The same, but the person can also change things |

When you choose the first one again, the old link never works again. The people who have used it stay, until you remove them.

**When somebody asks.** Who opens a link to something that is not shared can click **Request access**. This also works with a link to a recording or a comparison. Who can share the workspace then sees the question above the list of files, and clicks **Can view**, **Can edit** or **Decline**. The page of the other person opens by itself.

![Somebody asks to open a recording](access.png)

| Role | Can |
|---|---|
| **Can view** | Open and download recordings, open displays, see the results of the checks |
| **Can edit** | Also upload, change, move, delete and restore recordings, folders, DBC and ARXML files, displays and checks |
| **Owner**: who has created it, and the managers of the team | Also share, rename and delete the workspace, choose its standard display, and share a single recording with everyone |

Files count for the storage of the team, whoever has uploaded them. Those in **My workspace** count for you.

## Upload from a test bench {#access-keys}

With an access key, a program can upload recordings by itself, for example on a test bench. Nobody has to sign in there. Only people in a [team](#teams) who can edit the workspace can make one.

**Make a key:**

1. Click **Share** above the list, then **Access keys**.
2. Type where the key is used, for example the name of the test bench, and choose how long it works: **30 days**, **90 days** or **1 year**.
3. Click **Create key**, then **Copy key**. Do this at once: the key is never shown again.

![A new key, and the steps on the test bench](new-access-key.png)

**Set up the test bench.** The steps are below the new key. Later, you find them under the list of keys, in **How to set up a test bench**. Choose **Windows** or **Linux, macOS** first.

1. **Download the program:** click **Download meadas_upload.py**, and copy the file to the test bench. It requires only Python 3.9 or newer.
2. **Enter the key:** copy the line, and put your key between the quotation marks. On Windows, use PowerShell.
3. **Upload:** copy the line, and write the names of your files at the end. For example: `python meadas_upload.py https://meadas.example.com drive.mf4`

The button beside each line copies it. The key is only entered for this window of the test bench. To keep it, set the variable `MEADAS_KEY` in the settings of its system.

| What you want | How |
|---|---|
| Wait until Meadas has read the files | Add `--wait` |
| Go on with an upload that was interrupted | Start the program again with the same file |
| Know if it has worked | The exit code is 0 when all files were uploaded, and 1 when one has failed. The reason is in the output |
| The PC does not know the certificate of Meadas | Add `--ca` and the file with the root certificate of your company |

::: note
Who has the key can upload in your name, so treat it like a password. Use another key for each test bench. Then you can delete one without stopping the others.
:::

- A key can only upload to its workspace, and ask if its recordings are ready. It cannot list, download, change or delete anything.
- The recordings show your name, and count for the storage of the team.
- Click **Done** to see the list of keys, or open **Access keys** again. It shows when each key was last used. You see your own keys. Who can share the workspace sees the keys of all people.
- To stop a key, click the bin in its row. It stops at once.
- 14 days before the end of a key, you find a message behind the [bell](#notifications). A key cannot be made longer: make a new one, and replace the old one on the test bench.
- A key also stops when you cannot edit the workspace any more, when you are not in a team any more, or when the workspace is deleted.

![The access keys of a workspace. One of them ends soon](access-keys.png)

## Automatic checks {#checks}

Every new recording is checked after the upload. The list shows how much was found, for example **10 findings, 2 events**. It is bold when there is something to look at. Click it to see what, then click **Show** to open the recording at this place.

![What the checks have found in a recording](checks.png)

Click **Checks** above the list to choose what is checked in this workspace:

- **Bus health of logs:** which kinds of findings count, and from how many missing frames in a row.
- **Known problems:** the patterns of [solved cases](#knowledge-pattern). This is always on.
- **Searches for events:** your own rules, for example a speed above 95 km/h. Make one in the panel **Events** with **Save as check**, see [Events](#events).

![The checks of a workspace](checks-dialog.png)

After you have changed the checks, older results are marked as **outdated** until you click **Check all recordings again**.

::: note
The numbers are information, not a verdict. Nearly every recording has some findings, for example from messages that nobody uses.
:::

# The graph {#graph}

## Find and draw signals {#find}

Type words in any order into the search above the list. They can also be in the name of the message or group. The button **Ab** switches to other ways to search:

| You type | Mode | Finds |
|---|---|---|
| `wheel speed` | Words | Every signal with both words |
| `*Dem*` | Works in every mode | Every name with “Dem” in it |
| `Eng*`, `c?c` | Wildcards | `*` is any text, `?` is one character |
| `^Engine.*(Speed|Torque)$` | Regular expression | For experts |

![The words “wheel speed” find five signals](find-signals.png)

- **Double-click** a signal to draw it in a new lane, or select several with `Ctrl` or `Shift` and drag them into the graph.
- Drag a signal **onto a lane** to draw it together with the others there. Drop it on the time axis for a new lane.
- **Add all matches** draws everything that the search has found, up to 500 signals.
- **Long names:** drag the right edge of the list to make it wider. When a name still does not fit, scroll to the side with the bar below the list, or with `Shift` and the mouse wheel.
- The arrow in the heading of the list, or `Ctrl` `Enter`, collapses the list, so that the graph has more space.
- Removed too much? `Ctrl` `Z` brings signals back.

## Zoom and move {#zoom}

![The toolbar above the graph](toolbar.png)

| You want to | Do this |
|---|---|
| Zoom in time | Turn the wheel over the curves |
| Zoom to a part | Draw a rectangle with the left mouse button |
| Go back one zoom | `Backspace` |
| See everything | `F` fits the signals |
| Go to the time with data | The target in the toolbar, or `Shift` `G`. It goes to the data of the selected signals, or of all when none is selected |
| Move the view | Hold the right mouse button and drag |
| Move only in time | `Shift` and the wheel, or drag the window in the overview |
| Scale one axis | Turn the wheel over the axis, drag it to move it, double-click it to fit it |
| Fit to the time between P1 and P2 | `Shift` `F`. `I` changes only the time |
| Change only the time or only the axes | **X**, **Y** or **XY** in the toolbar |
| Change only the selected signals | **Selected** in the toolbar. **All** changes every signal again |

**Where is the data?** Some signals have data only in a short part of a long recording. When you draw them, Meadas goes to this part by itself. `Backspace` or `F` shows the whole recording again. When you see an empty lane, click **Go to the data at …** in it, or the target in the toolbar:

![KnockSensor has data only at the end of this recording](go-to-data.png)

**Lanes** gives each signal its own lane, and **One lane** draws them over each other. `B` stacks the signals of a lane, so that none covers another one:

![Four wheel speeds and the yaw rate in one lane, stacked with B](stacked.png)

## Change the grid {#grid}

The grid is what you see behind the curves. Click the grid button in the toolbar and choose one:

- **Lines**: thin lines, as at the beginning.
- **Dashes**: broken lines.
- **Dots**: only points, so that the curves stand out more.
- **No grid**: nothing behind the curves.

![Dots behind the curves, and the menu to change them](grid.png)

`G` hides the grid and shows it again. Meadas keeps your choice for all recordings, on every PC. Other people do not see it.

## Measure with probes {#probes}

A new recording opens with one probe, P1. When you open it again, it has the probes that you left.

1. Click **1 probe** or **2 probes** in the toolbar, or press `.` or `,`. The same key again switches them off.
2. Drag a probe, move it with the arrow keys and `Ctrl` (P1) or `Shift` (P2), or type the time into the player below the graph.
3. Read the values in the legend: at P1, at P2, and the difference.

![A hard stop: P1 at the first touch of the pedal, P2 when the car stands](probes.png)

- The values are always those of the **original samples**, also when the curve is drawn from fewer points.
- Hold a probe and move the mouse up or down: the signal next to the pointer shows its value.
- To move both probes together, hold one with the left button and press the middle button too, or use `Ctrl` `Shift` and the arrow keys.
- A probe between two samples shows the last sample. In the panel **Statistics**, **Probe between samples** changes this.

**Go from sample to sample:** select a signal, then press `<` and `>`, or click the buttons on both sides of the play button. When you zoom in far enough, every sample of the selected signals is a point. Point at one to see its value, time and number:

![Each recorded sample is a point](samples.png)

## Play the recording {#play-graph}

The player is below the graph. Its round button, the play button, moves P1 through the recording by itself, and the legend shows the values as they change.

1. Put P1 where it shall begin.
2. Click the round button, or press `Shift` `Space`. The same again pauses it.
3. Choose the speed next to it. **1×** is as fast as it was recorded, **0.1×** is slow motion, and **10×** is the fastest.

![P1 moves through a hard stop. The round button pauses it](play-graph.png)

- When P1 comes to the end of the visible time, the graph goes on to the next part. Zoom in or out before, to see less or more of it.
- At the end of the recording it stops. Click the button again to begin from the start.
- It stops too when you move P1 yourself.
- A value with **≈** is read from the curve while P1 moves. The exact one comes when it stands still.
- The car in the panel **Vehicle** drives along, see [Play it](#play).
- The video of the recording plays along, see [Watch the video](#watch).

## Watch the video {#watch}

When a camera has filmed the drive, Meadas shows its video below the graph. The video always shows the time of the probe.

1. Give the video the same name as the recording, for example `drive_01.avi` and `drive_01.mf4`.
2. Upload both, one after the other or together in a ZIP file. Meadas makes a video of it that every browser can play. That can take some minutes.
3. Open the recording, and then the tab **Video** below the graph, or press `Shift` `M`.
4. Move the probe. The video moves to the same time. Click the play button below the graph or below the video, and both play together.
5. Below the video is a line for the whole recording. Click it or drag its point to go to another time. The thick part has the video, and the small marks above it are your [bookmarks](#bookmarks).

![The video shows what the camera saw at P1](video-panel.png)

- With two probes, the video follows the one that you moved last.
- To see the car next to it, click **Side by side**, see [The vehicle and the video together](#side-by-side).
- **The names are different:** open the recording, then **Video**, and click **Add a video**, or drop the file into the panel. A video that is uploaded already is in the list there: click **Use it**.
- **In a ZIP file:** a video and a recording that are alone in their folder belong together, whatever their names are.
- **The video is too early or too late:** Meadas takes it that both were started at the same moment. If not, enter in **Video starts at** when the video begins, in seconds of the recording. If the camera was started first, enter a negative number, for example `-2.5`.
- **P1 is before or after the video:** click **Go to its start** or **Go to its end**.
- A recording has one video. **Replace** takes another one, and the bin removes it.

::: note
Meadas keeps only the video that it has made, without sound. Keep your original file. The video is deleted together with the recording.
:::

## Change how a signal looks {#style}

Double-click a signal in the legend, or press `Alt` `Enter`. With several signals selected, you change all of them.

![Properties of a signal: color, line, number format and limits](signal-properties.png)

With **Numbers** you choose [decimal, hexadecimal or binary numbers](#hex), and with **Decimals** how many digits come after the point.

**Limits** are two lines for the lowest and the highest allowed value. Beyond them the curve and its values are red, and **Find every time beyond the limits** lists each time in **Events**. Meadas remembers the look and the limits by the name of the signal, for all recordings.

## Hexadecimal and binary numbers {#hex}

Counters, checksums and status bytes are easier to read as hexadecimal or binary numbers.

1. Select the signals in the legend. With no signal selected, you change all of them.
2. Click **123** in the toolbar, right of the grid button, and choose **Hexadecimal** or **Binary**. **Decimal** goes back.

![A binary and a hexadecimal signal, and the menu to change them](number-format.png)

- `Shift` `X` goes from one to the next: decimal, hexadecimal, binary.
- The legend, the Y axis, the values at the curves, **P2 − P1**, **Table**, and **Min** and **Max** in **Statistics** all show these numbers. Point at a curve to see the decimal number too.
- `0x` stands before a hexadecimal number, and `0b` before a binary one. Each group of four binary digits is one hexadecimal digit.
- **Only whole numbers** can be written like this. A value such as 12.5 stays decimal, and so does the Y axis of its signal.
- States keep their names. Point at the curve to see the number of a state.
- When a binary number is too long for the Y axis, the axis shows hexadecimal numbers.
- Meadas remembers the choice by the name of the signal, for all recordings.

## Many signals at once {#many}

![The distances of 32 objects in one lane. Only the one at the pointer is highlighted](many-signals.png)

- **Point at a curve** or at its row in the legend: only this signal is highlighted, with its value.
- **Untick** signals in the legend to hide them. Their lanes fold into one line.
- Select some signals and press `−` to see only these, and again to see all. `Shift` `−` shows the others in gray.

# Values of a signal {#values}

The panels below the graph show the original samples in other ways. **Histogram** and **Spectrum** show the selected signal, for the visible time or from P1 to P2.

## Statistics {#statistics}

Click **2 probes**, and set P1 and P2. The panel **Statistics** shows the minimum, maximum, mean, RMS and standard deviation of every signal between them, and the number of samples. Click the name of a column to sort. Above the table, you see the time between the probes, and symbols that copy the table or save it as CSV.

![Statistics between the probes](statistics.png)

## Table {#table}

One row for each sample of a signal, or for each of its **changes**, with the values of all other signals at this time. Gray values are from an earlier sample. Click a row to put the probe there.

![The samples of EngineSpeed with the other signals at the same time](table.png)

## Histogram {#histogram}

How long the signal had which values, or was in which state. Click a bar to list all these times in **Events**.

The gray area has the usual values: for 90% of the time, the signal was inside of it. The lines **Mean** and **Median** show the mean, and the value that the signal was above and below for the same time. The line **P1** shows where the value at the probe is.

![For how long the engine ran at which speed](histogram.png)

## Choose the columns {#columns}

All tables below the graph work in the same way: **Trace**, **Statistics**, **Events**, **Table**, **Histogram**, **Bookmarks**, **Bus health** and **Diagnostics**.

1. Click **Columns** above the table, or right-click the header of the table.
2. Click a column to show or hide it. The menu stays open, so you can change several. Columns in gray are always there.
3. To make a column wider or narrower, drag its right end in the header. The lines there appear when the mouse is on the header. A double-click on a line fits the text that you see.
4. **Usual columns and widths** in the menu goes back to the start.

![The menu with the columns of a table](columns.png)

When not all columns fit, scroll the table to the side. Every table has its own columns and widths, and Meadas remembers them for all recordings. Only in **Table**, all signals are there again when you open another recording. **Histogram** has columns when it shows states.

## Spectrum {#spectrum}

Which frequencies are in the signal, for example of a vibration. The height is the amplitude in the unit of the signal: a sine of 3 V is a peak of 3 V. **Strongest** lists up to five frequencies that stand out of the noise. Their names are in the plot too. Click one in the list to look closer.

![The frequencies in the speed of an engine](spectrum.png)

The spectrum ends at half of the sample rate. Faster vibrations appear at wrong frequencies in every recording, so check the sample time first.

## XY plot {#xy}

One signal over another one. Select both and press `J`. Click a point to put P1 on it.

![Engine speed over vehicle speed: each line is a gear](xy-plot.png)

Tick **Color by time** to see when a point was recorded: faint at the start of the time range, strong at its end. The scale below the plot has the times.

![Two brakings: a soft one first, then a hard one until the car stands](xy-time.png)

# Computed signals {#computed}

A computed signal is a formula over other signals. It behaves like all others: you can draw it, measure it, search in it and export it.

## Quick formulas {#quick}

1. Select a signal in the graph and press `U`, or click **fx** next to the search.
2. Pick a quick formula and fill in the fields.
3. Click **Add signal**, or **Add and find**: this also lists every time at which the result is 1 in **Events**.

![A new signal that is 1 while the speed is above 95 km/h](quick-formulas.png)

| Find: 1 where something is wrong | Calculate |
|---|---|
| **Counter wrong:** does not go up by one | **Change per second**, **Smooth**, **Difference** |
| **Timeout:** too long since the previous sample | **How often** a signal changed to a value |
| **Value stands still**, **Too long at a value** | **Acceleration** and **Distance** from a speed |
| **Outside limits**, **Jump**, **Two signals differ** | **Engine power** from rpm and Nm, **Electrical power** from V and A |

## Write your own formula {#formula}

![The power of the engine, calculated from its speed and torque](computed-signal.png)

| Part of a formula | Meaning |
|---|---|
| `+ - * / % **`, `< <= == != >= >`, `and or not` | Comparisons give 1 or 0 |
| `derivative(x)`, `integral(x)`, `delta(x)` | Change per second, area in seconds, difference to the previous sample |
| `mean(x, 0.5)` | Moving mean over 0.5 s, without delay |
| `cycle_time(x)` | Seconds since the previous sample |
| `true_for(condition)` | For how many seconds the condition has been true |
| `count_true(condition)` | How many times the condition has become true |
| `where(condition, a, b)` | `a` where the condition is true, otherwise `b` |
| `min max abs sqrt exp log log10 floor ceil round sign` | As usual |
| `sin cos tan asin acos atan atan2`, `pi e` | Angles in radians |

For example, `where(BrakePressed == 1, VehicleSpeed, 0)` is the speed while the driver brakes.

- Signals with different sample times are combined at every time at which one of them has a sample.
- Characters that a formula cannot contain become `_`, so `n[rpm]` is `n_rpm`.
- To change a formula later, click the pencil next to the signal in the list.

# Events {#events}

**Events** lists every time range in which something is true, for example “the car brakes harder than 3 m/s² while it is faster than 10 km/h”.

1. Open the panel **Events**.
2. Choose a signal, a comparison and a value. For a state, choose its text, such as **Pressed**.
3. **Add condition** adds more. Choose whether all of them must be true, or any.
4. Enter how long it must last at least, or leave 0.
5. Click **Search**, then click a result. P1 goes to its start, and with **2 probes**, P2 goes to its end. `N` goes to the next one, `Shift` `N` to the one before. The line below each **Duration** shows which events were long.

![Hard braking in the city](events.png)

## Check many signals at once {#pattern}

To see which of many signals shows a fault, type a pattern instead of choosing a signal, for example `*_Status`, and pick **Any of the … signals that match**. Then type a text such as `Fault`, or a number.

![Which states of the driver assistance had a fault, and when](events-many.png)

- **Signals** lists every signal that matches: how often it happened, when for the first time and how long in total, or **Never**.
- **Events** lists the times, with the names of the signals.
- **Not checked** says why a signal could not be answered. It does not mean that it was fine.
- `*fail*` also finds `Test failed`. With `≠` and `OK` you find everything that is not OK.

## Search in other recordings {#many-recordings}

The same search works in any number of recordings, also of cars whose signals have other names or units.

1. Write the conditions in **Events**. Under **Use these conditions**, click **Search in other recordings**.
2. Tick the recordings. **Also show** adds signals whose values you want to see in the results.
3. Click **Search**. One table shows the hits of all recordings.
4. Click a hit: its recording opens with the signals in the graph and P1 at this place.

![Hard braking in six recordings](search.png)

When a signal has another name in a recording, Meadas suggests those that fit by their name, unit and comment, and asks you once:

![The other car calls its speed differently. Here, the AI has suggested which signal it is](search-names.png)

It never decides that alone, and it remembers your answer. Units are converted: `> 80 km/h` becomes `> 49.7` in a recording with mph.

**Save** keeps the search with its results. They stay after the recordings were deleted. The tables can be saved as CSV.

## Let Meadas search by itself {#save-check}

**Save as check** runs the search in every new recording of the workspace. The list of files then shows how often it was true, see [Automatic checks](#checks).

**Save as case** also saves the cause and the fix. Meadas shows them when the same is in a new recording, see [Recognize a solved problem](#knowledge-pattern).

# Several recordings {#several}

## Files as tabs {#tabs}

Every recording that you open gets a tab at the top of the window. Click a tab to change to this file. **All files** goes back to the list, and your tabs stay.

![Three test drives as tabs, with the same signals](file-tabs.png)

**Open several files at once:**

1. Tick the files in the list.
2. Click **Open in tabs**. Each file gets its own tab, and the first one is shown. Files that were open before stay open.
3. Click a tab to change to its file. The cross closes a tab. The file is not deleted.

You can also click one file after the other in the list, or click the **+** next to the tabs and tick more files.

**Each tab on its own.** Every file opens as you left it, with its own signals, time range and panels. What you change in one tab does not change the others.

**The same signals in all files.** Tick **Same signals and view** at the right end of the tabs, or in the window of the **+**. Then the signals, the time range, the probes and the panel stay the same when you change the tab, and what you change in one file is changed in all of them. When you tick several files in the list and click **Open with same signals**, this is on from the start, and the files take the place of those that were open.

**In a new tab of the browser.** Hold `Ctrl` and click the name of a file in the list. This helps when you have two screens.

**Many files.** The names of recordings are often long, and nearly the same. Then the tabs show only the part that is different, for example **…Run_03**. Point at a tab to see the whole name.

The button with the numbers, for example **3 / 10**, says that the third of ten files is shown. Click it for a list of all open files with their whole names. Type a part of a name to find a file, and click it, or press `Enter`.

![Ten files are open. The list shows their whole names](file-list.png)

- `Alt` `PageDown` and `Alt` `PageUp` go to the next and the previous file.
- The tabs have the order of the list of files. Choose **File name** in **Sort by** to sort it by name before you click **Open in tabs**.
- Up to 20 files can be open. When you open more, the oldest tabs close.
- Each window of the browser has its own tabs.

## Bus log and measurement file together {#two-files}

Often one drive has two files: a bus log (BLF or ASC), and a measurement file (MF4) with the signals from inside a control unit. Open both in one window. Then the signals of both are on one time axis, and the [assistant](#assistant) reads both.

1. Tick both files in the list.
2. Click **Open in one window**.

![Both files are ticked. The small button in a row does the same with one click](two-files-list.png)

When both files have the same name, such as `city.blf` and `city.mf4`, it is one click: **Open with city.mf4** next to the name.

The bus log is A, and the measurement file is B. Click A or B above the list of signals to see the signals of this file, and draw what you need. Put a signal of each file into the same lane to compare them.

![The request to brake on the bus (A) and inside the control unit (B)](two-files.png)

**The files stay as they are.** Nothing is merged, and you can still open each file alone. When you open the log again, the other file is there too. The cross next to its name takes it out of the window.

**The time.** Meadas puts the measurement file at the right place by itself. It uses the start times of both files, or, when they do not help, the signals that are in both. Is it not right? Click B, then **Automatic** or **By hand**, see [Match the time of two files](#move).

**Ask the assistant.** Open **AI Assistant** and ask your question. It finds signals in both files, and it can compare them: does the control unit say the same as the bus, how late is the bus, and where are they different? For example, ask “Do both files match, and what explains any difference?”. The answer says which files it could read.

![The assistant has compared both files](two-files-answer.png)

::: note
**Trace**, **Bus health**, **Diagnostics**, **Events** and the other panels below the graph show only file A. This is why the bus log is A. For the panels of the other file, open it alone. The [automatic checks](#checks) look at each file by itself.
:::

You can open up to four files in one window. The assistant reads only files that are in the same workspace.

## Compare in one graph {#compare}

**Compare**, or `Shift` `A`, draws the signals of up to three other recordings into the same lanes. The open recording is A, the others are B, C and D. MF4 files and bus logs can be mixed.

1. Click **Compare**.
2. Click the recording that you want to add. When both were recorded at the same time, it is put at the right place in time. With the tick at **Draw the signals of the graph from it too**, its signals with the same names are drawn at once.

![The window to choose a recording. Its last line leads to the tabs](compare-window.png)

Do you want to see one file at a time, and switch between them? Click **Open as tabs** at the bottom of this window, and tick the files. See [Files as tabs](#tabs).

![The speed and acceleration of two drives in the same lanes](comparison.png)

Events, table, histogram, spectrum, XY plot and trace always show only the open recording.

## Match the time of two files {#move}

Every device has its own clock. One file begins at 0 s, another one at 5000 s, and some have the real date and time. So the same event can be at different times in two files. Move B until both fit. The files are not changed.

1. Click B above the list of signals.
2. Click **Automatic**.

![Automatic has found the place where the signals of both files fit](move-recording.png)

**Automatic** compares signals that have the same name in both files, such as the speed. It does not matter where the clocks begin, and which units the signals have. Below the buttons you see which signals fit, and how well. **Move back** puts B where it was before.

When Meadas says that nothing fits, the names are often different. Draw a signal of A and one of B that show the same in one lane, and click **Automatic** again.

To do it yourself, click **By hand**, then drag the curves of B sideways in the graph with the left mouse button. `Esc` stops a drag. Another click on **By hand**, or `Esc` again, ends it, and the left button zooms as before.

| Move B | How |
|---|---|
| Until the signals fit | **Automatic** |
| With the mouse | **By hand**, then drag the curves |
| By some seconds | Type the number, or use the arrow keys in the field |
| To the same start | **Same start**. The first samples of both files are at the same time then |
| To where it was in reality | **Real time**, from the start times in the files. For a bus log and a measurement file, Meadas finds the time zone if only one fits |
| Until an event matches | Put P1 on the event in A and P2 on the same event in B, then click **P2 to P1** |

Meadas remembers the place, and the assistant uses it too. Only B, C and D can be moved, because all times are those of A.

# Keep and share your work {#keep}

## Displays {#displays}

A **display** keeps the arrangement of the graph under a name: signals, lanes, colors, scaling, limits, computed signals, and the choices in the panels below. It finds signals by their names, so it works with every recording that has them.

1. Arrange the graph as you like.
2. Click **Displays**, or press `S`. Enter a name and click **Save**.
3. In another recording, click **Displays** and choose it.

![The displays of a workspace](displays.png)

The **star** makes a display the standard of the workspace. It opens by itself in every recording that somebody opens for the first time. Only who can share the workspace can choose it.

## Bookmarks {#bookmarks}

`Shift` `B` writes a comment at P1, or for the time from P1 to P2. Everybody who can open the recording sees it. The panel **Bookmarks** lists all of them. Click one to go there. With many bookmarks, type a word of the comment into the search above the list.

![Comments in the graph and in the list](bookmark.png)

## Work on a recording together {#live}

With **Collaborate**, several people work on one recording at the same time, each on their own computer. One person has control. The others see the same: signals, time, probes, and the panels below, with the same rows of the trace.

1. Open the recording. The others must be able to open it too, see [Share a workspace](#share).
2. Click **Collaborate**, or press `Shift` `J`. Then click **Start**. You have control.
3. Click **Copy link** and send the link to the others. Or they click the red **Collaborating** next to the file in the list, or **Collaborate** and **Join** in the open recording.

![Bob sees what Ann does, and where Ann points](live.png)

The bar at the top shows who is there, who has control, and who works alone. Each person has a color, which is the same for everybody.

**Control goes from one person to the next.** Nobody can take it away by accident:

1. Click **Request control**. The bar then says that you wait.
2. The person with control sees your question, and clicks **Give control** or **Not now**.
3. When there is no answer for 15 seconds, for example because the person is not at the desk, you can click **Take control**.

![Bob asks Ann for control](live-control.png)

| If you want to | Do this |
|---|---|
| Show something yourself | **Request control**. When nobody has control, click **Take control** |
| Let somebody else show something | **Give control**, and choose the person |
| Look at something else for a moment | Just do it: zoom, move a probe, scroll the trace, or open another panel. You then work alone, and the others do not see it |
| See the same as the others again | **Follow** and the name of the person who has control |
| Get everybody back to what you show | **Call everyone**. Who works alone sees your call, and clicks **Follow** or **Continue independently** |
| Go back to your own view | **Leave** |
| Leave, but keep what you see now | **Leave with this view** |

**Point at something.** When the person with control, or somebody who sees the same, points at the graph, the others see a dot in the color of this person, with the name of the signal. Pointing at a signal in the legend works too. The eye in the bar hides these dots for you.

To say “look here”, hold `Alt` and click in the graph. The others see a large ring there for a few seconds, also when they have hidden the dots.

Everybody who can open the recording can join and ask for control. New bookmarks, computed signals, DBC and ARXML files appear for all by themselves.

::: note
Meadas does not send any sound. Use it together with a call. The session ends when the last person leaves.
:::

## Export signals {#export}

1. Select signals in the graph, or nothing for all of them.
2. Click **Export**, or press `W`.
3. Choose the format, the signals and the time, and click **Download**.

![Export the original samples](export.png)

| Format | What you get |
|---|---|
| **CSV** | A table with one row for every recorded time, or one for each step of a **raster** |
| **MF4** | The signals with their own sample times, units and texts, for other measurement tools |
| **Signal list** | No samples, only which signals they are, with their lanes, colors and formulas. Send it to a colleague, who opens it with **Import** |

**Import** also reads a text file with one signal name in every line, for example from Excel. An export always has the original samples, up to 10 million values.

## Pictures and videos {#pictures}

- `Shift` `S` saves the graph as a picture, `Shift` `C` copies it, for example for a presentation.
- `Shift` `R` saves a video in which P1 moves through the signals. When **Vehicle** or **XY plot** is open, it is below the graph in the video too.

![A video of the time between the probes](video.png)

The browser makes the video while it plays, so it takes a bit longer than the video itself. Leave the tab in front until it is ready.

# Bus logs and trace {#trace}

This chapter is about recordings with frames: BLF and ASC files, and [MF4 files of data loggers](#mf4-frames). Other MF4 files and ByteSoup files have no trace.

## Attach a DBC or ARXML file {#attach}

Without such a file you see only raw frames. To get the names and values:

1. Look above the list of signals. Meadas compares the IDs of the log with all files in the library of the workspace, and shows the ones that fit. Each file is there once, with all channels where it fits.
2. Click **Attach**. The file goes to all channels that are shown with it. With several files, **Attach all** takes all of them.

![A log without a DBC file. Meadas has found the files for both channels](databases.png)

**5 of 5 IDs** means that the file describes all 5 IDs on this channel. With several channels, hold the mouse over a channel to see its number. To use only one of the channels, click **Attach file** and choose the **Channel** there. The cross hides the suggestion for this recording. When two versions of a file know the same IDs, the lengths and cycle times of the messages decide. If these are the same too, the version that this recording already has on another channel is suggested. If there is none, you see all of these files: choose the right one before you click **Attach**.

Is the file not in the library yet?

1. Click **Attach file**, then **Choose DBC, ARXML, KCD or SYM files**. You can choose several files at once.
2. **Channel** can stay on **Automatic, where it fits**: each file goes to the channel that has its messages. An ARXML file with several buses goes to all their channels.

Under **or use one from the server**, the files that fit best come first. To decide yourself, choose the **Channel** before the file.

You do this once: later recordings with the same messages get the same files on the same channels by themselves. When there is a new version of a file, see [Replace a DBC or ARXML file with a newer version](#replace-database).

| Bus | File | Attach it to |
|---|---|---|
| CAN, CAN FD | DBC, ARXML, KCD or SYM | **CAN 1**, **CAN 2** … |
| LIN | ARXML | **LIN 1** … |
| FlexRay | ARXML | **FlexRay 1** … |
| Ethernet | ARXML | **Ethernet PDU 1** …, because the signals are in the PDUs inside the frames |

## Frames in an MF4 file {#mf4-frames}

Many data loggers write the frames of their buses into an MF4 file, often next to measured signals. Meadas shows both, and you do not have to do anything for it. Open the file:

- **Frames** of CAN, CAN FD and LIN are in **Trace**. **Bus health**, **Diagnostics** and everything else in this chapter work as with a BLF file. Only for the bus load, choose the bit rate yourself.
- **Signals of the file** are in the list on the left from the start.
- **Signals in the frames** come into the same list when you [attach a DBC or ARXML file](#attach).

![An MF4 file of a data logger: its own signals, those of the DBC file, and the trace](mf4-frames.png)

Is a signal there twice, such as **EngineSpeed**? Then one is measured, and one is from the bus. Draw both into one lane to compare them.

**Time:** an MF4 file has the time of the world (UTC), and Meadas shows it in the time zone of your PC. When you export its frames as BLF or ASC, the new file has this local time too, because these formats do not know time zones.

::: note
Did you upload the file before Meadas could read frames in MF4 files? Then upload it again. Frames of FlexRay and Ethernet in MF4 files are not in the trace yet.
:::

## Replace a DBC or ARXML file with a newer version {#replace-database}

Is there another version of an attached file in the library that fits better? Then you see it below the attached file, with the reason: it knows more IDs, or the lengths and cycle times are right for more messages.

![Another version of the attached file knows one more ID](database-better.png)

1. Click **Compare** to see in a new tab what is different between both.
2. Click **Replace**. If the old file is on several channels, they are below the reason, and it is replaced on all of them. The values are read again with the new file, and later recordings get the new one too.

Signals with the same names stay in the graph, and also in computed signals and events. If the new file does not have a signal, it goes from the graph, and a message says which one. The cross keeps the old file for this recording, and hides the hint.

::: note
A file can also be **newer and matches equally well**. The frames of a log cannot show if a factor or a name has changed. So click **Compare** first.
:::

Is the new version not in the library yet? Click **Databases** above the list of files and upload it there, then open the recording. Nothing is ever replaced without your click.

## Read the trace {#read-trace}

![The trace below the graph. One frame is open and shows its signals](trace.png)

- **Chronological** shows every frame in the order of the recording.
- **Fixed position** shows one row for each ID, with its last frame at the probe. Bytes that have just changed are bold.
- The small arrow opens a frame with all bytes and signals. Click a signal there to see its place in the data. **Draw** adds it to the graph.
- With **Link to probe**, the trace follows P1, and a click on a row moves P1.

![The same log in fixed position](trace-fixed.png)

| Column | Meaning |
|---|---|
| **Δt** | Time since the frame before, of any ID |
| **Δt ID** | Time since the frame before with the same ID: the cycle time. Click the name of the column to see the longest gaps first |
| **Ch** | The channel: `1` is CAN 1, `L1` LIN, `F1` FlexRay, `E1` Ethernet and `P1` the PDUs in it |
| **DLC**, **Len** | The code in the frame, and the number of bytes |

Shift+click a second row to measure the time between two frames. **Columns** shows more of them, such as **Send node**, **Date and time** and **Data as text**: see [Choose the columns](#columns).

## Copy and export frames {#export-frames}

1. Click a row. `Shift` and a click on another row selects all rows between them, and `Ctrl` and a click selects one more row, or takes it out again. `Shift` `↓` and `Shift` `↑` also select more rows.
2. Press `Ctrl` `C`, or click **Copy** above the trace. Paste the rows into Excel or an e-mail. They have the columns that you see.

![Seven rows are selected. Copy and Export are above the trace](trace-select.png)

To get a file instead, click **Export** above the trace:

1. **Frames:** choose **Selected**, **P1 to P2** or **All in the trace**. A filter of the trace holds for the file too, so you can export only one message. **P1 to P2** is there with **2 probes**.
2. **File:** choose the format, and click **Download**.

![Export the selected frames](trace-export.png)

| Format | What you get |
|---|---|
| **CSV** | A table with one row for each frame: time, channel, ID, message, send node, direction, type, DLC, length and data |
| **BLF**, **ASC** | A log for CANoe, CANalyzer or Meadas, with the times of the recording. Only the frames of CAN are in it |

You can also right-click the selected rows and copy or export them there. For the values of signals, use **Export** at the top of the window: see [Export signals](#export). In **Fixed position**, you can copy one row with a right-click, and **Export** saves the frames of the whole trace.

## The trace in its own window {#trace-window}

See the trace and another panel at the same time, for example next to **Diagnostics** or on a second screen:

1. Open **Trace**, and click the symbol with the arrow at the right end of the tabs. In **Diagnostics**, the same symbol is next to each **Trace** in the details.
2. Put the new window next to the main window.
3. Click a row in **Messages** of **Diagnostics**, or in **Bus health**. The trace goes to this time, and shows only the frames of this row. In **DTCs**, click **Trace** in the history.
4. Click a row in the trace. P1 in the main window goes there.

![Diagnostics in the main window, and the trace of the same message next to it](trace-window.png)

Close the window, or click the symbol at its upper right, and the trace is back in the main window, at the same rows. When you set a filter in the trace yourself, it stays: then a click on a row only moves the trace to its time.

::: tip
`Ctrl` and a click on **Trace** in **Diagnostics** or **Bus health** also opens the window. If nothing opens, the browser has blocked it: allow pop-ups for the address of Meadas.
:::

## Filter and find {#filter}

| You want to | Do this |
|---|---|
| See only some messages | Type IDs or names, several with a comma: `0x100, Vehicle*`. Or click **Messages** and tick them |
| Hide a message | Right-click a row, then **Hide this message** |
| See only changes | Click **Filter**, and choose **Changed only** or **Changed, except counters and CRCs** |
| See only errors, or one direction | Click **Filter**, and tick **Errors only**, or choose **Only Rx** or **Only Tx** |
| See all frames again | **Clear these filters** in the same menu. When no frame is left, **Show all frames** also empties the search |
| Find bytes | Type them into **Bytes**: `8B 30`, `8B ?? 30` for any byte between, `2: 8B` only at byte 2. `Enter` goes to the next frame |
| Go to the next frame of this message | `Alt` `↓`, and `Alt` `↑` for the one before |
| Keep a row in sight | The pin in front of a row in **Fixed position** |

![The menu of the button Filter. The number says how many of its filters are on](trace-filter.png)

![Every message of the recording can be ticked](messages.png)

A right-click on a row offers more: draw all signals of the message, compare the frame with the selected one, [change the message](#change), or write a comment there.

![The menu of a row](trace-menu.png)

## Change a CAN log {#change}

Do you want to know how a test or a tool reacts to another speed, a missing message or a wrong checksum? Make a new log with this change. The original stays as it is.

1. Open a BLF or ASC file, or an MF4 file with frames, with its DBC or ARXML file. To change only a part of the time, put P1 and P2 at its start and end.
2. Click the pencil next to **Import**, or press `Shift` `E`. In the trace, you can also right-click a row and click **Change this message**.
3. Click **Add a change**. Choose what to change, the message, the signal, the value and the time. Then click **Add to the list**.
4. Add more changes if you need them. Meadas makes them one after the other, from the top to the bottom. The arrow moves a change up.
5. Enter a **Name**, choose **BLF** or **ASC**, and click **Create recording**.
6. When it is ready, click **Open it**, **Compare with this one** or **Download**.

![A list with three changes. The new recording gets all of them](changes.png)

| Change | What happens |
|---|---|
| **Set to a value** | The signal has this value in every frame |
| **Ramp from one value to another** | The signal goes evenly from the first to the last value |
| **Add an offset**, **Multiply by a factor** | Each value is changed by the same amount or factor |
| **Hold the last value** | The signal stands still. With a live counter, it looks as if the ECU hangs |
| **Remove the message** | Its frames are missing, for example to test a timeout |
| **Delay the message** | Its frames come later, in the same order. When the time ends, the next frames wait until the late ones are sent |
| **Add a message** | More frames with the data that you enter, once or again and again. The ID can be new |
| **Make the checksum incorrect** | A fault on purpose, to see if a receiver finds it |

![One change: the speed is 0 for two seconds](change-form.png)

**Correct the checksums of changed frames** is on from the start, so a receiver accepts the new values. Meadas must know the algorithm for it. When it does not, it says so. Then choose the algorithm in **Bus health** first, see [Counters and CRCs](#counters).

**Save list** saves the changes as a file. **Open list** takes them for another recording with the same messages.

Everybody can see that such a recording is not real: it has the mark **Changed** in the list of files and next to its name. Click the mark next to the name to see each change, and how many frames it has reached. **Edit and create again** opens the original with the same changes.

::: note
Only frames of CAN and CAN FD are in the new recording. LIN, FlexRay and Ethernet are left out. Messages that are protected with SecOC cannot be signed again, so a receiver rejects them after a change. Do not send a changed log to a vehicle on the road.
:::

## LIN, FlexRay, Ethernet and container PDUs {#buses}

All buses of a log are in one trace:

![LIN, FlexRay and Ethernet in one trace](buses.png)

- **LIN:** checksum errors and missing responses are error frames.
- **FlexRay:** the ID is the slot, the channels A and B, and the cycle, such as `23 A+B [5]`.
- **Ethernet:** the ID is the protocol with the port, such as `UDP 30490`. The PDUs and SOME/IP messages in the frames have rows of their own.

A **container PDU** is a long frame that carries several PDUs. With an ARXML file, Meadas splits it, and each PDU can be used like a message:

![A container and its PDUs in fixed position](containers.png)

# Databases {#databases}

The files that describe a bus are called databases. You can look into them and compare two of them, also without a recording. Click **Databases** above the list of files.

## Open a database {#open-database}

1. The page lists all database files of one workspace. Click one to open it. **Library of “…”** at the top says which workspace it is. Click it to choose another one.
2. The file is not there? Click **Open file**, or drop it on the page. DBC, ARXML, KCD and SYM files can be opened.
3. Click a message on the left. On the right you see its cycle time and sender, and all signals with their place, factor, unit and names of values.
4. **Bit layout** draws where the signals are in the message.

![All database files of a workspace. Two are ticked to compare them](database-library.png)

![The messages of a DBC file, and the signals of one of them](database.png)

**Message, signal or ID** searches the whole file. `*Pressure*` finds every message that has a signal with this word in its name, and marks these signals. An ARXML file can have several buses. Choose another one in **File**. **All databases** goes back to the list.

::: note
A file that you open goes to the library of the workspace, where recordings can use it too. The bin in its row deletes it again. This is not possible as long as it is attached to a recording.
:::

## Compare two databases {#compare-databases}

This shows what is new in the next version of a file, before you use it.

1. Tick both files in the list, and click **Compare**. Or drop both at once on the page. The one that was added first is the **Old file**. The two arrows between the files swap them.
2. The numbers at the top say how many messages are different, and how much that matters. Click **Breaks decoding** to see only these messages, and click it again to see all.
3. The list on the left has every message that is not the same, the most important ones first. Click one to see what has changed.
4. **What it means** says what the change does, for example that values read too high with the old file.
5. Tick **Reviewed** when you have looked at a message. The line below the list shows how far you are. **Hide reviewed** leaves only the rest. Others see it too, see [Review together](#database-review).

![What is different in the new version of a DBC file](database-compare.png)

| Mark | What it is |
|---|---|
| **Breaks decoding** | With the other file, values are wrong or missing: another ID, place, type, factor or offset, or a removed signal |
| **Check it** | The values are correct, but a name, unit, text, length or cycle time differs, or an element was added |
| **Harmless** | Comments, nodes and limits |

A message with several changes counts for each of them.

- **New names are found:** a message or signal with a new name is one that has changed, not a removed and an added one. **Probably renamed** means that the name and also the ID or the place are new, but nearly everything else is the same. Check these yourself, see [Messages with a new name](#database-similar).
- **The same change in many messages** is one row, for example a new name of a node. Click it to see the messages, and click one of them to see everything that is different in it. Without the tick at **Combine repeated changes**, each message has its own row.
- **Different kinds of files** can be compared too, for example a DBC file with one bus of an ARXML file. Both must describe the same kind of bus.
- **Show it to others:** click **Copy link** and send the link. It opens the same comparison. To go through it at the same time, see [Go through a comparison together](#database-together). **Export** saves the list as a CSV file for Excel, or prints a report. In the print window you can also save it as a PDF, for example for the supplier of the file.

## Review together {#database-review}

Several people can share the work on one comparison. Everyone who can open the workspace of the files sees the same review.

1. Click **Copy link**, and send the link to your colleagues. They also find the comparison under **Comparisons**, at the top of the page **Databases**.
2. Tick **Reviewed** at each message that you have looked at. Your name is next to it, and the others see it after a few seconds. In the list, reviewed messages have a check mark. Point at it to see who it was, and when.
3. Write what the others should know into **Write a comment**, below the changes, and click **Comment**. Your name and the time are added.
4. The list shows how many comments a message has. Tick **With comments** below the list to see only these messages.

![Who has looked at a message, and what they say about it](database-review.png)

- **Comparisons** lists every comparison that somebody has reviewed, commented or worked on together. It says how many messages are reviewed, how many comments there are, and who changed something last. The trash can deletes a comparison with its review. People who can edit the workspace can do this. When others have written comments, only the owner of the workspace can.
- Point at the number of reviewed messages below the list to see how many each person has done.
- You can comment on a repeated change too, and on each of its messages.
- The trash can deletes your own comment. Who can share the workspace can delete all comments.
- **Export** has the names and the comments too, in the CSV file and in the report. Look at them before you send it to somebody outside.
- People who can only view the workspace see everything, but cannot tick or comment.
- When you join or separate two messages by hand, there is something else to look at. So the new pair is not reviewed, and has no comments. They come back when you undo it.

::: note
A review belongs to these two files, in this order. The next version of a file starts with a new one. When one of the files is deleted from the workspace, its reviews and comments are deleted too.
:::

## Go through a comparison together {#database-together}

In a call, you can look at the same difference at the same time. This works as for [a recording](#live).

1. Open the comparison, click **Collaborate**, and then **Start**. You have control.
2. Click **Copy link** and send the link to the others. Or they click the red **Collaborating** under **Comparisons**.
3. Go through the list. The others see the same message, tab, filters, node, and pairs that were chosen by hand.

![Bob sees the message that Ann looks at](database-together.png)

- The initials in the list show where the person with control is, and those who work alone.
- When somebody ticks **Reviewed** or writes a comment, all others see it at once.
- **Request control**, **Give control**, **Call everyone** and **Follow** work as in a recording.
- After **Leave**, the comparison stays open. It is still in the list under **Comparisons**.

## Only one node {#database-node}

A database has the messages of all nodes, which are the ECUs on the bus. Often only one of them matters to you.

1. Choose it in **Node**, on the right above the files. The list says for each node how many of its messages are different.
2. Choose if you want to see what the node **Sends**, what it **Receives**, or both.

![Only what is different for one node](database-node.png)

- Of a message that the node only receives, you see changes of the message, and of the signals that this node reads. A change in another signal does not matter to it, so it is not in the list.
- The numbers at the top, the list and **Export** are only about this node then. **Used in this workspace** still counts all nodes.
- **A node with a new name** is one node in the list, for example **GNSS (was GPS)**. It is found because it still sends and receives the same. Check it yourself when the list says **probably was**.
- **Reviewed** is separate for each node, because each has other changes. Comments are the same for all.
- **Node** is also there when only one file is open. Then the list has only the messages of the node.

::: note
The names come from the files. A SYM file has no names of nodes, only **ECU** and **Peripherals** as senders. Some ARXML files do not say who sends and receives.
:::

## Look at a message in detail {#database-details}

When a message has changed, there are five tabs on the right:

- **Changes** has only what is different.
- **Bit layout** draws both messages next to each other, one row for each byte. Signals that have changed are colored. Point at a signal to see it in both files.
- **All signals** has every signal in one table. Where the files differ, the old value is crossed out, and the new one is next to it.
- **Values** shows what the change does to real values, see below.
- **Similar messages** is for messages with a new name, see the next section.

![The places of the signals in both files](database-bits.png)

With **Multiplexer** you choose which signals the picture shows, when some of them take turns at the same place.

To see the real values:

1. Click **Values**, and choose a **Recording**.
2. Each signal with other values has two curves: the same frames, read with the old and with the new file. Point at them to see the numbers.
3. Look for values that cannot be right. A yellow sign says when values are outside of the limits in the file.

![The same frames, read with both files](database-values.png)

## Messages with a new name {#database-similar}

The tool finds most messages that have a new name. You can see how sure this is, and change it.

1. Click a message. When its name is new, you see how much of its signals is the same, for example **82% alike**: their names, places, factors and units. **100% alike** means that all of this is the same. Comments, limits and nodes do not count.
2. Click **Similar messages**. The list has the messages of the other file that are most like it, and what each of them is compared with now.
3. Is another one right? Click **Compare** in its row. The two are one message then, with the mark **Chosen by hand**.
4. Are the two different messages? Click **Separate**. Then one is **Removed**, and the other one is **Added**.

![A message that is gone, and the messages of the new file that are like it](database-similar.png)

- Look here at messages that are **Added** or **Removed**. The number on the tab says how many similar ones there are. A new message can be a copy of another one.
- The right one is not in the list? Type a part of its name or its ID in **Another message or ID**.
- The other message can already have a partner, see **Compared with**. **Compare** takes it away, and a yellow line says which message is **Removed** or **Added** by this. **Undo this step** brings it back.
- **Used in this workspace** and **Export** use your choice too.

::: note
Your choice is remembered in this browser. For others, copy the address of the page: it has your pairs. The line above the numbers says how many there are, and **Undo it** or **Undo all** removes them.
:::

## Displays and checks with new names {#database-usage}

Displays, checks, [solved cases](#knowledge-pattern) and the vehicle view find signals by their names. When the new file has another name for one of them, the field **Used in this workspace** is yellow, and says how many they are.

1. Click **Show where**. The list has each signal, its new name, and where it is used.
2. Leave the tick at the signals that are right. Those that are only probably the same have no tick at first.
3. Click **Use the new names**. The displays, checks and cases of the workspace are changed.

![Which displays and checks use a signal with a new name](database-usage.png)

::: note
After that, the displays, checks and cases fit to recordings with the new file, and no longer to those with the old one. To take it back, swap the two files and do the same. In your vehicle view, choose the signals again yourself.
:::

## Which file fits to a recording {#database-fit}

You have two versions of a file, and do not know which one the car had?

1. Compare the two files, and click **Check with a recording**.
2. Choose a **Recording**. With several channels, choose the **Channel** too.
3. The answer is above the tables. The lower table has each message that fits to only one of the files, by its ID, length or cycle time.

![A recording shows which of two files is right](database-fit.png)

A new factor, unit or name cannot be found in this way, because the frames look the same. For a factor, look at the [values of the message](#database-details).

## All buses of an ARXML file {#database-buses}

When you compare two files with several buses, all of them are compared at once. The table shows how much is different in each. **Show** opens one of them, and **All buses** next to the two files goes back to the table.

![All buses of two ARXML files](database-buses.png)

# Bus health {#bus-health}

The panel **Bus health** checks every frame of a log by itself. It needs a DBC or ARXML file to check counters, checksums and values.

## Findings {#findings}

![What was found on the bus](bus-health.png)

| Kind | What was found |
|---|---|
| **Timing** | Frames are missing, a message starts late or stops early, or the whole channel is silent |
| **Live counter** | The counter stands still, jumps, or never changes |
| **Checksum** | The checksum does not fit the data |
| **Invalid value** | The value is outside of its range, or marked as not available or as an error |
| **Error frame** | Error frames on the bus, with their type if the log has it |
| **Controller** | The CAN controller of the logger was error passive or off the bus |
| **Unlike database** | Another cycle time or length than the file says, a message that was never sent, or an ID that no file has |

1. Click a row. P1 goes to the start, and with **2 probes**, P2 goes to the end.
2. **Trace** shows the frames of this message at this time. **Draw** adds the signal to the graph.
3. **Report from** says how many frames in a row must be missing until it counts.
4. The arrow above the list saves it as CSV, for Excel or a report.

**Above the list** you see how many findings there are of each kind. Click a kind to see only these, and click it again, or **All**, to see everything. The red marks on the right show where in the recording they are. Point at a mark to read it, and click it to go there. A finding about the whole recording has no mark.

## Counters and CRCs {#counters}

**Counters and CRCs** lists every counter and checksum with its result: OK, wrong, or why it cannot be checked. Click **Wrong**, **Lost frames**, **Cannot be checked** or **OK** above the list to see only these.

![Each counter and checksum with its result](bus-counters.png)

Meadas finds them by their names, such as `AliveCounter` or `CRC`. If one is missing in the list, enter a part of its name in **Counter and CRC names**.

It also finds out by itself how a checksum is calculated: it tries the usual kinds, among them the AUTOSAR E2E profiles. An ARXML file can say it exactly. If neither fits, click **Algorithm** in the row. There you can choose a standard and enter its Data ID, or write your own algorithm. While you type, it is tried with frames of the recording:

![How a checksum is calculated, tried with frames of the recording](checksum.png)

## One algorithm for many messages {#many-checksums}

You do not need to set the algorithm for each message. Apply it to some messages, or to all of them, in one step:

1. Click **Apply an algorithm** above the list of **Counters and CRCs**. In the window of one checksum, **Use it for many messages** does the same, and takes its algorithm along.
2. Under **Algorithm**, choose a standard, or one of **My algorithms**. For your own, choose **New algorithm …**, and enter its **Name** and **How it is calculated**.
3. If the algorithm needs a value, such as `DataID`, a field for it appears. One number holds for every message. If each message has its own number, copy two columns from Excel and paste them: the message and its number.
4. Look at **With this algorithm**. Meadas tries the algorithm with up to 500 frames of each message, and shows how many fit.
5. Tick the messages. The box at the top of the list ticks all of them. **Select those that fit** ticks only the messages that the algorithm is right for.
6. Click **Apply to … messages**. All checksums are then checked again.

![An algorithm of a supplier, tried with every message. It fits seven of them](checksum-many.png)

**Not OK now** in the list above the messages hides the checksums that are already right. The line below the messages says when the algorithm does not fit some of those that you have ticked. You can still apply it, but these checksums will then be reported as wrong.

To take it back, open the window again, choose **Automatic**, tick the messages, and click **Apply to … messages**. Meadas then looks for the algorithm by itself again.

## Messages and bus load {#load}

**Messages** shows the cycle time, the longest gap and the checks of every message, next to what the file says. Click **Findings** or **Longest** to see the worst ones first. Above the list, **With findings**, **Not in a database** and **Never sent** show only these messages. The last two are only there with a DBC or ARXML file.

![All messages with their cycle times](bus-messages.png)

**Bus load** shows how busy each CAN channel was. If the log does not have the bit rate, choose it there.

![The load of the CAN channels](bus-load.png)

# Diagnostics {#diagnostics}

The panel **Diagnostics** reads what a tester and the ECUs have said to each other on CAN, CAN FD and Ethernet (DoIP): trouble codes (DTCs), identifiers such as the VIN, sessions, routines and software downloads. The language is UDS, ISO 14229-1. You do not need a DBC or ARXML file.

## Read requests and responses {#read-diagnostics}

1. Open a BLF or ASC file, or an MF4 file with frames, and click **Diagnostics** below the graph. **Messages** is open.
2. Each row is a request with the response of one ECU. Click a row: P1 goes there, and the details open on the right, with both messages.
3. On the right, move the mouse over a line. Its bytes are marked.
4. Click the small arrow in front of a DTC to see its status alone.
5. **Trace** at the top of the details shows the frames of this ECU and the tester at this time. The symbol in the first column of the list does the same. When you come back to **Diagnostics**, the same row is still open. The symbol next to **Trace** opens the trace in [its own window](#trace-window), so that you see both.
6. The cross at the top of the details closes them. Then the list has the whole width again.

![The answer with 11 DTCs. The bytes of the first one are marked](diagnostics.png)

| Column | Meaning |
|---|---|
| **Request → response** | The CAN IDs of the tester and of the ECU. On Ethernet: their addresses |
| **Service** | What was asked for. `0x19` reads DTCs, `0x22` reads data, `0x14` clears DTCs |
| **Request data**, **Response data** | The bytes of the message, such as `22 F1 90`. The bytes that only split a message into CAN frames are left out |
| **Response** | The answer in a few words. A refusal is red, with its code (NRC) |
| **After** | How long the ECU has needed. `+1`: it has asked once for more time |

**Request length** and **Response length** show the number of bytes. They are hidden at first. [Choose the columns](#columns) says how to show, hide and drag columns. The border between the list and the details can be dragged too.

::: tip
The list shows the first 64 bytes of a message, and `…` when there are more. Click the row to see more of them on the right. To see the CAN frames as they were recorded, click **Trace**.
:::

## Find a message {#find-diagnostics}

| You want to | Do this |
|---|---|
| Find a DTC, an identifier or a word | Type it into the search: `P0301`, `VIN`, `0xF190`, `0x22`. With several words, all must fit |
| See only one ECU or one service | Choose it in **All ECUs** or **All services** |
| See what was refused | Click **Negative** above the list |
| See requests without an answer | Click **No answer** |
| See messages with lost frames or wrong lengths | Click **Damaged** |
| See everything again | Click **All** |
| Also see the service that only keeps the session open | Tick **Tester present** |

The numbers next to **All**, **Negative**, **No answer** and **Damaged** say how many rows there are. They follow the search and the other choices.

The arrow above the list saves its rows as CSV, always with all columns.

::: note
Some data stay as bytes. A message does not say how long the data of an identifier are, or what they mean. Meadas says so, and does not guess. A file with [names and units](#diagnostic-names) helps.
:::

## Trouble codes (DTCs) {#dtcs}

**DTCs** lists every trouble code of each ECU once, with all that the recording says about it.

1. Click **DTCs** in the panel **Diagnostics**. Codes that had a fault come first.
2. Click a DTC. Its history is on the right: each new status, and when it was cleared.
3. **Message** opens the message with all its bytes. **Trace** shows its frames, and the symbol next to it shows them in [a second window](#trace-window).
4. Below the history, open the **Snapshots and extended data** that the tester has read.

![The history of a DTC that was cleared and came back](dtcs.png)

| Column | Meaning |
|---|---|
| **First status** | The status when the DTC was read for the first time. Move the mouse over it to see all bits |
| **Last status** | What is known at the end of the recording |
| **Changes** | How often the status was another one than before |
| **Cleared (s)** | When the ECU has cleared the DTC, the last time |
| **Back (s)** | When the DTC had a fault again after that |

The search also finds the names of DTCs, if a [file](#diagnostic-names) has them. To see only some DTCs, click one of these above the list: **With a fault**, **Failed at the end**, **Confirmed at the end**, **Status changed**, **Cleared** or **Back after clearing**. The number next to each says how many there are.

::: note
**no longer reported** means that the tester has asked for a status that the DTC had before, and the ECU did not name it. **later not asked for** means that the tester only asked for other status bits. Then nobody knows if the DTC is still there.
:::

## Diagnostics over Ethernet (DoIP) {#diagnostic-ethernet}

Newer cars often use Ethernet for diagnostics. If the BLF or ASC file has the Ethernet frames of the tester, everything in this chapter works in the same way.

1. Open the file, and click **Diagnostics**. The column **Ch** shows `IP1` for Ethernet channel 1.
2. Each ECU has an address, such as `0x1001`, and no CAN ID. Each message says from whom to whom it goes, so you enter nothing in **Identifiers**.
3. **Trace** shows all frames of DoIP at this time. A frame can have several messages, and a long message needs several frames.

![A tester that talks to two ECUs over Ethernet. One ECU cannot be reached](diagnostics-ethernet.png)

| You see | Meaning |
|---|---|
| `0x0E80 → 0x1001` | The tester `0x0E80` asks the ECU `0x1001` |
| `0x0E80 → 0xE400, 0x1002` | The tester asks several ECUs at once with the address `0xE400`. This is the answer of `0x1002` |
| **Not delivered**, with a reason | The car has refused the message. The ECU has never got it. **No answer** above the list finds these too |
| **Some diagnostics over Ethernet are encrypted** | The tester uses a secure connection (TLS). Nobody can read it from a recording |

::: note
Files of Wireshark (PCAP) cannot be opened yet. Record the Ethernet channel as BLF or ASC.
:::

## Names and units {#diagnostic-names}

The standard has names for only a few identifiers, and none for trouble codes. A file adds those of your ECUs. Then you read **Engine speed = 1726 rpm** instead of `1A F8`, and **P0301-00 Cylinder 1 misfire** instead of only the code.

| You have | Do this |
|---|---|
| A description of the ECUs, as a PDX, ODX-D or CDD file | [Use it](#diagnostic-odx). It has names, units, texts and snapshots |
| Only a list, or nothing | [Write a CSV file](#diagnostic-csv) |
| Several files | Use them together. If several have the same DID or DTC, a CSV file goes first, then PDX and ODX-D, then CDD |

## Use a PDX, ODX-D or CDD file {#diagnostic-odx}

The people who develop or test an ECU often have such a file:

- **ODX-D** is the format of a standard. Many programs can save it.
- **PDX** is a ZIP file with several ODX files inside.
- **CDD** is the format of CANdelaStudio. If you can get the same ECU as PDX or ODX-D, use that one: Meadas can read more of it. The format CDD is not public, so compare one or two values with another tool first.

To use the file:

1. In the panel **Diagnostics**, click **Names**.
2. Click **Choose file** and choose the file.
3. The table shows each ECU of the recording. Look at **In this file**: is it the right one?
4. If the file has variants of an ECU, choose the one in your vehicle.

![Each ECU of the recording with its variant in the file](diagnostics-variant.png)

| In the list | Meaning |
|---|---|
| **Automatic** | The ECU in the file with the same CAN IDs, or the same address on Ethernet. Of its variants, only what they all have is used |
| **Automatic: not found** | No ECU in the file has these CAN IDs or this address, or several have them. Choose one, or leave it |
| A variant | Everything of this variant |
| **Do not use this file** | This ECU gets nothing from the file |

::: note
Choose the right variant. Two variants can have another factor for the same value. With the wrong one, the value is wrong, and Meadas cannot see that. If you do not know the variant, keep **Automatic**, or read the software version in **Messages** and ask the people who made the file.
:::

- **Where a name is from:** click a message. Below its bytes you see **Names from** with the file and the variant.
- **Parts that cannot be read:** the dialog says how many there are. Their data stay as bytes, all others are fine.
- **CDD files without CAN IDs:** some have none, and Meadas finds no Ethernet addresses in them. Then the list says **Automatic: not found**, and you choose the ECU.
- **Later recordings** get the file and the variant by themselves. Look at the variant again when it is another vehicle.

## Write a CSV file {#diagnostic-csv}

1. In the panel **Diagnostics**, click **Names**.
2. Click **Save a file to fill in**. It has a line for each identifier (DID) and each DTC of the recording that no other file describes.
3. Open it in Excel, fill in the column `name`, and save it as CSV. You can leave lines without a name.
4. Click **Choose file** and choose it. The names are in **Messages** and in **DTCs** now.

![A file with names is used for this recording](diagnostics-names.png)

| Column | What to write | Example |
|---|---|---|
| `type` | `DID` or `DTC` | `DID` |
| `id` | The number of the DID in hexadecimal digits, or the DTC. `P0301` means all its failure types, `P0301-00` only one | `0xF40C` |
| `ecu` | The CAN ID of the ECU, for its requests or its responses, or its address on Ethernet. Empty: for all ECUs | `0x7E8`, `0x1001` |
| `name` | The name or the text | `Engine speed` |
| `length` | How many bytes the value has. Empty: all that follow | `2` |
| `factor`, `offset` | Value = factor · number + offset | `0.25`, `0` |
| `unit` | The unit | `rpm` |
| `signed` | `yes` if the number can be negative | `no` |

- **Text or bytes:** leave `factor`, `offset`, `unit` and `signed` empty.
- **Several values in one DID:** write a line for each of them with the same `id`, in the order of the bytes. If they do not follow each other, or are only some bits, [write the layout](#diagnostic-layout).
- **A new version:** choose a file with the same name again. It replaces the old one in this recording.
- **Later recordings** in the same workspace use the file by themselves, if they have these ECUs. The cross next to a file stops that.
- **Several files** can be used together. Everybody in the workspace sees the names.

::: note
If the length in the file is wrong, Meadas shows the bytes and says so. If a line cannot be read, the whole file is refused, and the message names the line.
:::

## Write a layout with bits {#diagnostic-layout}

A response can have many values: some have several bytes, others only one bit. Write a line for each value with the same `id`, and say where it is. These columns are also in the file from **Save a file to fill in**. Leave empty what you do not need.

| Column | What to write | Example |
|---|---|---|
| `byte` | The first byte of the value. The first byte after the DID is 0. Empty: after the value in the line before | `2` |
| `bit` | The lowest bit of the value. The lowest bit of a byte is 0, the highest is 7 | `1` |
| `bits` | How many bits the value has | `3` |
| `order` | `intel` if the lowest byte is first, `motorola` or empty if the highest byte is first | `intel` |
| `texts` | What the numbers mean, as in the lines below | `0=Off` |

An example: the DID `0xF500` has 7 bytes, and each row here is one line of the file. The byte 2 has three values: the bit 0, the bits 1 to 3, and the bits 4 to 7.

| `name` | `byte` | `bit` | `bits` | `length` | `order` | `factor` | `unit` | `texts` |
|---|---|---|---|---|---|---|---|---|
| Engine speed | 0 | | | 2 | | 0.25 | rpm | |
| Ignition | 2 | 0 | 1 | | | | | 0=Off, 1=On |
| Gear | 2 | 1 | 3 | | | | | 0=Neutral, 1=First |
| Oil level | 2 | 4 | 4 | | | 10 | % | 15=Not available |
| Battery voltage | 3 | | | 2 | intel | 0.001 | V | |
| Torque | 5 | | | 2 | | 0.1 | Nm | |

![A response, split into its values. The byte with the gear is marked](diagnostics-layout.png)

- **Several texts:** put the sign | between them, without a comma, as in `0=Off|1=On`.
- **Always write `byte` for bits.** Values in the same byte have the same `byte`.
- **All bytes must be there.** If the response has more bytes than your last value, add a line for the rest, for example with the name `Reserved`. Otherwise Meadas shows only the bytes, and says so.
- **Bits in several bytes:** with `length`, `bit` counts from the lowest bit of these bytes together. Look at `order` too: it says which byte is the lowest one.
- **Texts and numbers together:** with a factor or a unit, all numbers without a text are shown as numbers. The oil level above is 80 %, or "Not available".

## See values as curves {#diagnostic-curves}

Many testers read the same value again and again, for example the engine speed. Meadas makes a signal of each such number, so you see it in the graph like any other signal.

1. Use a [file with names and units](#diagnostic-names). Only the file says which bytes are a number.
2. In **Messages**, click a response to `0x22`.
3. On the right, above the bytes, click **Draw** with the name of the value. With one probe, P1 stands at this response.

![The engine speed, as a tester has read it](diagnostics-curves.png)

All these signals are also in the signal list, below **Diagnostics** with the CAN ID or the address of the ECU. The search finds them by name and by number, such as `0xF40C`.

- **Each point** is one response of the ECU. Between two points, nobody has asked.
- **States** such as "on" and "off" are shown with their texts.
- **A text among numbers**, such as "not available", makes a gap in the curve.
- **Everything else works as usual:** P1 and P2, statistics, **Events**, computed signals, comparing and the export.

::: note
When you choose another file or variant, the curves change too. Look again at values that you have written down before.
:::

| You miss a signal | Reason |
|---|---|
| The value is a text or bytes, such as the VIN | Only numbers become curves |
| It is in a list whose length changes | Nobody knows which entry is the same one in the next response |
| It was written (`0x2E`), or is in a snapshot | Only what was read with `0x22` becomes a curve |
| You have entered your own CAN IDs in **Identifiers** | Curves are only made for the ECUs that Meadas finds by itself |

## When an ECU is missing {#diagnostic-ids}

Meadas finds the CAN IDs by itself, from what the frames contain:

1. Nearly all frames of an ID must look like diagnostics: first the length, then a service of UDS. For example, `02 10 03` is a request with 2 bytes, for service `0x10`.
2. The answer to a request has the number of the service plus `0x40`, so `0x10` is answered with `0x50`. The ID that gives the fitting answers belongs to the ID of the requests.
3. An answer must come soon after its request. Messages that are sent all the time, or that fit only by chance, are left out.

To change them:

1. Click **Identifiers**.
2. Enter the ID of the requests and the ID of the responses of each ECU. **Add ECU** makes a new line.
3. Click **Use these identifiers**.

![The identifiers that were found](diagnostics-identifiers.png)

From now on, Meadas reads only these IDs, and a yellow line above the messages says so. Click **Find automatically** in it to go back.

![Only the entered identifiers are read](diagnostics-own.png)

Your IDs belong to this recording. Other recordings find theirs by themselves, also in tabs with **Same signals and view**. Only a [display](#displays) that you open yourself brings its IDs along.

ECUs on Ethernet are not in this list, because they need no CAN IDs. They are always found.

# The vehicle view {#vehicle}

The panel **Vehicle** (`Shift` `V`) draws the car at P1, from the signals in the recording. It shows its path, its lamps and doors, and everything that its radars and cameras saw. When P1 moves, the car moves.

![Around the car: what the front radar, the camera and the corner radars see](vehicle-around.png)

::: note
The picture shows what the sensors have **sent**, not what was really there. It plays back the recording and does not calculate what would happen with other inputs.
:::

## Choose the signals of the car {#vehicle-signals}

You do this once for each kind of car.

1. Open **Vehicle**, then **Signals**. Meadas has already suggested signals with usual names.
2. Check them, and choose those that are missing. At least a speed, the wheel speeds or GPS is needed.
3. Click **Keep these signals**. Every later recording with these names uses them.

![The signals of the car, and the picture that they give](vehicle-signals.png)

**What must the signal be?** Click the name of an input, such as **Steering wheel**. Below it you read its specification:

| Line | What it says |
|---|---|
| **Definition** | What the signal tells |
| **Unit** | The units that are possible, and which one is used when the signal has none |
| **Usual range** | From the smallest to the largest usual number |
| **Positive** | In which direction the number gets larger |
| **Zero** | What 0 means |
| **Values** | For a state, such as a lamp or a gear: all states, and what a number means |
| **Used for** | What Meadas does with it |
| **Name in a mapping** | The name of the input in a mapping file |

![The specification of the steering wheel](vehicle-signals-help.png)

1. Read the specification.
2. Choose the signal that fits to it. To check a signal, look at it in the graph: its unit, its range and its positive side must be the same.
3. Click the name again to close the specification. In the large window, `Esc` or a click anywhere else closes it too.

- Only lines that make sense are there. A lamp has no **Usual range**, for example.
- The usual unit is behind the name of each input that is measured.
- **A wrong unit:** when the unit of a signal is not possible, such as `Nm` for an angle, a red text says which units the input needs. If only the unit in the file is wrong, correct it with the pencil.

**More room.** Click **Large window** above the list. All inputs are then side by side, in several columns.

![The signals of the car in the large window](vehicle-signals-large.png)

- **Check the picture** goes back to the car. What you have changed stays, but it is not kept until you click **Keep these signals**.
- `Esc` or the cross goes back too.

**Find one input.** Write a part of its name into **Find an input or a signal**, such as `steering`. Only the inputs that fit are shown, also those in closed groups. The usual names of a signal work too, such as `Gierrate`, and the name of a chosen signal: it shows what the signal is used for.

![Only the inputs about steering](vehicle-signals-find.png)

- **Pencil:** what the numbers mean, for example that gear 7 is reverse. Factor, offset and unit are there too.
- **Unit:** write the unit that the signal has, such as `mph`. Meadas converts it by itself. A unit that is not known or does not fit gets a red frame, and below it you see which ones are possible. A unit that fits but is not the right one, such as `mph` for `km/h`, cannot be found this way: check the values in the list.
- **Other road users:** choose the signals of one object, such as `Obj01_DistX`. The other objects are found by themselves.
- **New sensor:** one more radar or camera with its own signals and its place on the car.
- **Save mapping** writes all inputs into a table for Excel. Fill in the names of your signals, and read it with **Load mapping**. This is the quickest way for a car with many signals. There are empty tables for it, see [Sample recordings](#samples).
- If curves are mirrored, change **Positive yaw rate**.

![The unit of a speed with a typing error](vehicle-unit.png)

When a signal cannot be used, a message in **Vehicle** names it and says what you can do. Of a very long name you only see the end: point at it for the whole name. The cross closes the messages. The same ones do not come back while the recording is open, but new ones do.

## Play it {#play}

- The play button below the graph, or `Shift` `Space`, moves P1 by itself, see [Play the recording](#play-graph). In full screen, it is below the picture.
- The two buttons below the picture go one step back or on. **Step** says how far.
- Click the path or the graph to put P1 there.
- `Shift` `R` saves it as a video.

## The vehicle and the video together {#side-by-side}

See what the sensors have sent, and next to it what the camera has filmed.

1. Open **Vehicle** or **Video**.
2. Click **Side by side** at the right of the tabs, or press `Shift` `P`. The car is on the left, and the [video](#watch) on the right.
3. Click the play button below the graph. The curves, the car and the video play together.

![The car on the left, and what the camera saw at the same time on the right](side-by-side.png)

- Both show the time of P1, also when you move P2.
- Drag the border between them to make one of them larger. When the car has enough room, the list with its values comes back.
- Click **Side by side** again to see only one of them. A [display](#displays) remembers the choice.

## Five views {#views}

**Path** shows the whole way that the car drove, and **Follow the car** the way close to it.

![The path of a whole recording](vehicle-path.png)

The best path comes from GPS, the four wheel speeds and the yaw rate together. Without GPS, small errors add up: it is good for single manoeuvres, but not for a whole drive. Below the picture, you choose with **Path from** what the path is made from, and read how exact it is.

**Around the car** shows the car from above with the road to the right. Turn the wheel to zoom. Point at an object to see [which signals it comes from](#object-signals).

**3D** shows the same from **Behind**, **Driver**, **Side** or **Above**. Drag to look from another side.

**Car parts** shows the car alone, and [which part a signal belongs to](#car-parts).

![The same kind of scene in 3D: another car cuts in](vehicle-3d.png)

| In the picture | Meaning |
|---|---|
| Color of a box | The sensor that sees it. The same thing can be seen by several sensors |
| Dashed or pale | The sensor only predicts where it is |
| Bold frame | A function of the car has selected this object, for example to follow it |
| Arrow | Where it is in one second, at its speed |
| Dashed and solid lines | The lane lines, as the camera says |

Boxes, lines and the path are measured. The shape of a car or a person inside of a box is only a picture for its type.

## Which part of the car is it? {#car-parts}

See where a signal belongs in the car: a wheel, a radar, the engine.

1. Open **Vehicle** and click **Car parts**.
2. Click a signal in the list **Signals and car parts**. A line points at its part, and the picture turns to it. All other parts are pale.
3. Click the name of a message above its signals to see all parts of this message.

![The signal of a wheel speed, and a line to its wheel](vehicle-parts.png)

It works from the other side too: click a part in the picture, and the list shows only its signals. **Show all signals** brings the others back.

![The car is taken apart, and a click on the engine shows its signals](vehicle-parts-apart.png)

| Button | What it does |
|---|---|
| **Take apart** | Moves the parts away from each other. Drag it to the left to put the car together |
| **See through the rest** | Switch it off to see the other parts in their colors too |
| **Whole car** | Puts the car together, and chooses nothing |
| **Show it in the graph** | At the bottom of the list: adds the curve of the chosen signal |

- The list has the signals that are chosen under **Signals**, see [Choose the signals of the car](#vehicle-signals). If one is missing, choose it there.
- Behind each signal you see its part. **Whole car** is for signals such as the speed. **Not in this car** means that the car in the picture does not have this part.
- Below the name of the part you see the value of the signal at P1.
- Is a part hidden? Take the car apart first, then click it.
- Drag to look from another side, and turn the wheel to zoom.

::: note
The car is a picture and not your vehicle. For driver assistance, the lines point at the sensors that such a function usually uses. No recording says which ones your car really uses.
:::

## Which signals does an object come from? {#object-signals}

1. Point at an object in the picture. A small window shows which sensor has sent it, and in which signals.
2. Click the object. Its row opens in the list **Around the car**, with **Signals** and everything else that the sensor says about it.
3. Click the name of a signal to see its curve. **Show these in the graph** takes all that are listed. When there are more, **more signals** shows them.

![A car that two sensors see, and the signals that it comes from](vehicle-object.png)

- Behind the name of the sensor you see how the signals of the object are called, such as `Obj03_…`. The **ID** is another number: the sensor gives it to the object, and it does not say which signals these are.
- After the click you need no mouse: the object keeps its frame, and its signals, place and speed are written at it. They change while P1 moves or plays, see [Play it](#play).
- Point at a row in the list: this object gets a second frame in the picture.
- When several sensors see the same thing, each one has its own row and its own signals.
- Lines, traffic signs, traffic lights and the functions of the car have **Signals** too: click their row in the list.
- Click the object again to close its row. It works in **3D** too.

## Driver assistance {#functions}

What the car does by itself is written in the picture: orange for a warning, red for a strong warning and for braking. The list **Functions of the car** has all of them, with their values.

![A child runs onto the road, and the car brakes by itself](vehicle-functions.png)

| Short | Function |
|---|---|
| ACC | Adaptive cruise control |
| FCW, AEB, EBA, AES | Collision warning, automatic braking, brake assist, automatic steering |
| LDW, LKA | Lane departure warning, lane keeping assist |
| BSW, LCA | Blind spot warning, lane change assist |
| RCTA, RCW, Rear AEB | Cross traffic behind, collision from behind, automatic braking backwards |
| DOW, PDC | Door open warning, parking collision warning |

Meadas shows what the car has sent. It does not say whether a function should have braked or warned.

## Dashboard {#dashboard}

**Dashboard** above the picture shows the instruments of the car at P1: speed, engine speed or electric power, gear, brake pressure, cruise control and all warning lamps. It is slim at first, and shows only the lamps that are lit:

![The slim dashboard below the 3D view](vehicle-dashboard.png)

The arrow in its corner, which appears when you point at it, makes it larger. Then it also has the road as the sensors see it, the numbers on the dials, the angle of the steering wheel, and the lamps that are off:

![The large dashboard while the car brakes for a child](vehicle-dashboard-large.png)

- **ACC**, at the top: the set speed, the chosen time gap and the distance to the car ahead. It is gray while the driver drives faster.
- **BRAKE:** the bar is the pressure in the brakes, and the white mark the pressure from the pedal. A bar without a mark means that the car brakes by itself.
- **Electric cars** show the power of the motor instead of the engine speed: blue while it drives, green while it charges the battery.
- **Doors:** the car in the picture shows which ones are open, and a message says it.

![Doors and the trunk are open](vehicle-doors.png)

A part without a signal is left out. Check the signals under **Signals**, **Dashboard**.

# AI suggestions {#ai}

If your administrator has connected an AI, it helps to find signals whose names are hard to guess. The buttons **Ask the AI** are only there in this case, and only for people in a [team](#teams). It only suggests, and you decide.

## Describe what you look for {#ai-find}

1. Type into the search of the signal list what you look for, in your own words and language.
2. Click **Ask the AI**.
3. Check the answer. **+** adds a signal to the graph.

![An example: the AI has found three signals for a description. What it answers depends on the AI that is connected](ai-find.png)

While you wait, a bar moves, and you see for how many seconds the AI has been working. This is the same everywhere where the AI looks for signals. It can take a minute, and you can go on working in the meantime.

![The AI is looking for signals](ai-waiting.png)

It finds signals, not events. For “when did the driver brake”, use [Events](#events).

## Two more places {#ai-more}

- **Search in other recordings:** when Meadas asks which signals are the same, **Ask the AI** adds suggestions, marked with `AI`, and says why.
- **Vehicle → Signals:** **Ask the AI** fills in the inputs that have no signal yet.

A recording can have more signals than the AI can read at once. Then Meadas compares all of them with what you look for, by name, message, unit, comment and the texts of the states, and shows the AI those that fit best. Below the answer you see how many. When a signal is missing, write its message into **Look only in** and ask again. Descriptions and states come from the DBC or ARXML file, or from the MF4 file itself. When you uploaded an MF4 file with an older version of Meadas, upload it again, so that all its states and sources are known.

An MF4 file can say for each signal which control unit it comes from. Point at the signal in the list to see it: “From ACC_ECU”. You can write this name into **Look only in** too.

::: note
The AI can be wrong and still give a good reason. Check its suggestions, above all the unit and the message.
:::

**What is sent to the AI for these suggestions:** your description, and the names, messages, units, comments and states of signals. **Never** samples, file names or people. With **Look only in** you limit which messages it may see: `ESP*, CAN 1` only sends these, and `-Diag*` leaves these out.

## The token for the AI {#ai-token}

Each question to the AI uses a token. There are three kinds:

| Token | Who provides it | Who pays for it |
|---|---|---|
| **Personal token** | You | Your account at the AI provider |
| **Team token** | A manager of [your team](#team-token) | The contract of your team |
| **Meadas token** | Meadas | Your team, with the [monthly bill](#team-bills). Free of charge when your server has no prices |

A manager of your team selects whether the members use the team token, the Meadas token, or personal tokens. You can always use a personal token instead. You get one from your AI provider, or from the department that is responsible for it. For [GitHub Copilot](#ai-copilot), you do not need a token.

If you need a personal token and have not entered one, Meadas asks you for it:

![Without a token, you cannot ask yet](ai-token-needed.png)

1. Click **Enter a token**. Or click your **name** at the top right, and next to **AI**, click **Enter** or **Change**.
2. Select **Personal token**. Under **AI**, select the provider of your token. The list is only there when your administrator has connected several.
3. Paste your token into **Token**.
4. You can enter another **Model** that your token may use. Leave it empty to use the one that is shown in the field.
5. Click **Save**. Meadas tests the token with a very short question. If the AI refuses it, you see the reason, and nothing is saved.

![A personal token for the AI](ai-token.png)

From then on, all your questions use this token, and never the questions of others. A token only works for the AI for which you have entered it. **Delete my token** removes it immediately.

With a personal token, the assistant only works while you have the recording open, see [Ask a question](#assistant-ask).

When your token no longer works, for example because its limit is reached, Meadas tells you. It does not change to another token by itself.

## Use GitHub Copilot {#ai-copilot}

When you have GitHub Copilot, for example for your work in VS Code, you can use it here too. You sign in with GitHub, and your questions use your own plan.

1. Click your **name** at the top right, and next to **AI**, click **Enter** or **Change**.
2. Under **AI**, choose **GitHub Copilot**. It is only there when your administrator has connected it.
3. Click **Sign in with GitHub**. The page of GitHub opens in a new window.
4. Choose the account that has GitHub Copilot, and allow Meadas to use it.
5. Meadas tries Copilot with a very short question. Then the window of GitHub closes, and you can ask the AI.

![Sign in with GitHub](ai-copilot.png)

- **Model:** leave it empty, and you get the one that you see in the field. With `auto`, Copilot chooses a model for each question. You can enter another one that your plan has, and click **Save**.
- **Your plan:** one question to the assistant asks Copilot several times. All of this counts for your plan. When it is used up, Meadas tells you.
- **Copilot only answers.** It cannot see your files, your repositories or your other chats from here.
- After the next sign-in to Meadas, you sign in with GitHub again. **Remove my sign-in** removes it at once.

::: note
When Meadas says that your account may not use GitHub Copilot here, you have chosen an account without a plan, or this plan does not allow Copilot in other tools. Try **Sign in with GitHub** again with another account. If this does not help, ask the person who manages your plan.
:::

## Use the team token or the Meadas token {#ai-token-server}

You do not have to do anything: after you join a team, your questions use the token that its manager has selected. To return to it after you have used a personal token:

1. Click your **name** at the top right. Next to **AI**, click **Change**.
2. Select **Team token** or **Meadas token**. Only the one of your team is there. You see its **AI** and its **Model**.
3. Click **Save**. This applies in all your browsers.

If there is a daily limit for the **Meadas token**, a bar shows how much of it you have used today. Each day begins at 00:00 UTC.

::: note
If there is only **Personal token**, your team uses personal tokens. Ask a manager of your team to select another [token](#team-token). If **Personal token** cannot be selected, the AI of your server does not use HTTPS. Ask your administrator.
:::

## When your AI limit is reached {#ai-limit}

Your team can have a [limit](#team-limits) for each person and month. It only applies to the **Meadas token**. Next to **AI** in your account, you see how much of it you have used **This month**.

1. Click **Request more**. You also find it below your question when the limit is reached.
2. Enter the **Additional amount** and the **Reason**.
3. Click **Send request**.

![A request for an additional AI budget](ai-limit.png)

The managers of your team review the request, and you are notified of the decision. The amount applies to this month only. Until then, you can use a personal token.

If your team has reached its monthly limit, only a manager can raise it.

## How many tokens you have used {#token-usage}

With a personal token, you pay for what you use. Meadas counts it for you.

1. Click your **name** at the top right. Below **AI**, you see how many tokens your personal token has used today, and in the last 30 days.
2. Click **Show the token usage**. You also find this in the window where you enter your token.

![The tokens of the last 30 days, and what they were used for](token-usage.png)

- Above, you see the sums for **Today**, the **Last 7 days** and the **Last 30 days**. **90 days** and **365 days** show a longer time.
- Point at a column to see the number of this day. Each day begins at 00:00 UTC.
- The table says what the tokens were used for, and with which model. **Tokens sent** are your question with everything that the AI needs to answer it. **Tokens received** are the answer.
- **Requests** can be more than your questions: the assistant asks the AI several times for one answer.
- All your personal tokens count together, from all your browsers. The numbers stay when you delete a token or sign out. Questions with the team token or the Meadas token are not included.

Only you see this window. Administrators see how much each person uses the AI, but never your questions.

::: note
The numbers are what the AI says about each answer. When it does not say them, Meadas shows how often you have asked. The very short question that tries your token is not counted. What you have to pay is what your AI provider says.
:::

## How your token is protected {#ai-token-safe}

- **Until you sign out:** Meadas keeps your token until you click **Sign out**, at most 12 hours. After the next sign-in, you enter it again. You also enter it again in another browser.
- **Encrypted:** the key to open it is in the sign-in of your browser. Nobody can read it from the files, the database or a backup of the server. Meadas only shows its last letters.
- **For your questions only:** it is opened for each of your questions, and only sent to the AI that you see in the window. Who controls the server could read it at this moment, so only use it on a server that you trust.

What you can do yourself:

1. Create a separate token only for Meadas, and give it a spending limit and an end date, if your AI provider has this.
2. Take a token for work, not one of a private account.
3. If you think that somebody else has it, revoke it at your AI provider. **Delete my token** only removes it from Meadas.

Your sign-in for [GitHub Copilot](#ai-copilot) is protected in the same way. You can take it back on GitHub: in your settings, click **Applications**, then **Authorized GitHub Apps**, and next to Meadas **Revoke**.

## Learned signals {#learned}

What people confirm with **Keep these signals** or in a search is remembered in the workspace and suggested to everybody there, also without an AI. You find the list under **Share**, **Learned signals**. You can take back what you said, and save or load the list as CSV.

![What people in this workspace have confirmed](learned-signals.png)

# The AI Assistant {#assistant}

Ask a question about a recording, such as “Why does the front left wheel lock?”. The assistant looks at the recording step by step, reads what your team [knows](#knowledge), and proposes causes and what to do next. It is only there if your administrator has connected an AI, and only people in a [team](#teams) can ask.

![An example: the assistant has answered a question. What it answers depends on the AI that is connected](assistant.png)

## Ask a question {#assistant-ask}

1. Open the recording. A log needs its [DBC or ARXML file](#attach), else the assistant does not know the signals.
2. Click **AI Assistant** in the lower panel, or press `Shift` `K`.
3. Write what you want to know. Say what you have seen and when, for example “The engine stops at 80 s. Why?”.
4. Click **Ask the assistant**.

![A new question](assistant-ask.png)

At the top, **Sources** shows where the assistant can search for the answer. **Source code** is only there when you have chosen some. The questions below the field are examples: click one to write it into the field.

You see each step as it happens, and how many there can be at most. When Meadas finds something wrong in the first answer, the assistant looks again and corrects it, see [Tested causes](#assistant-tested). This can take some minutes, and you can go on working. Leave the recording open until the answer is there. **Stop** ends the work, and **Continue** goes on.

::: note
Only your browser can open [your personal token](#ai-token), so the assistant waits when you close the recording. It goes on when you open it again. With the [team token or the Meadas token](#ai-token-server), you can close the recording or the browser: the assistant goes on, and the answer is there when you come back.
:::

All questions about this recording are in the list on the left, with the date and time when somebody asked. For a conversation, this is the time of its last question. When a long question does not fit, drag the line between the list and the question to make the list wider, or hold the mouse on the question to read all of it.

The line next to **Ask the assistant** says what the assistant starts with. With source code, it also says that **parts of the source code go to the AI**. The text below it says what else the AI gets.

The assistant knows which signals are in your graph and which time you look at. So zoom to the interesting place before you ask.

::: tip
The assistant finds signals by their names and comments. When the names say little, such as `xK_x7`, it helps when the comment in the DBC file says what it is: “Wheel speed front left”. In a recording with very many signals, add the important ones to the graph before you ask, or use **Look only in**.
:::

With **Knowledge for** you say which [tags](#knowledge-tags) count, such as your vehicle and its version. The assistant then only uses knowledge that has all of them, and what has no tag at all. This choice stays for your next questions in this workspace. You only see it if the knowledge has tags.

With **Skill** you say how the assistant works. A [skill](#knowledge-skills) is a method for one kind of problem, such as **Faults in the communication on the bus**. You do not have to choose one: with **The assistant chooses**, it takes the skills that fit to your question. Choose one yourself when you know which method is right, or to try a new one. The assistant then only uses this one. **Content** shows its text, and the cross next to it goes back to **The assistant chooses**. A skill for source code is only in the list when you have chosen a version under **Source code**.

![The list of the skills](assistant-skill.png)

The skills of **Your team** are at the top. Point to a skill, or go to it with `↓`, and you read all of it next to the list: when to use it, what it needs, and its steps. In a narrow window, each name has a short text below it instead.

The lists of **Skill**, **Source code** and **Add a linked ticket** work in the same way: you see what each entry is, and the tick shows what is chosen. When there are many entries, write a part of the name into **Search**. With the keyboard, `↑` and `↓` go through the list, `Enter` chooses, and `Esc` closes it.

With **Clarifying questions** you say whether the assistant may ask you something, see [When the assistant asks you](#assistant-back).

## When the assistant asks you {#assistant-back}

Sometimes a question can mean different things. Or the assistant needs to know something that no signal shows, for example whether a part was replaced. Then it asks you, before it does most of its work.

![The assistant wants to know which of two problems you mean](assistant-back.png)

1. Read the question. The small text below it says why the assistant wants to know this.
2. Click an answer, or write your own into the field. You can also do both: click an answer, and write more about it.
3. You do not know it? Click **Unknown**.
4. Click **Answer**. The assistant goes on.

You do not want to answer? Click **Continue without an answer**. The assistant then takes what is most likely, and the answer says so under **Assumptions**.

**When you do not answer**, the assistant goes on by itself after 10 minutes. The time is next to **Continue without an answer**. With [your personal token](#ai-token), the 10 minutes only count while the recording is open.

Before you ask, choose under **Clarifying questions** how you want it:

| Choice | What the assistant does |
|---|---|
| **When needed** | It asks only when your question is not clear, or when something important is missing. It asks once, with up to 3 questions. This is the usual choice |
| **Always ask first** | It asks one question after the other, up to 6, until the problem is clear. Only then does it look for the cause. Good for a difficult problem, or when you do not know yet how to describe it |
| **Never ask** | It never asks. Good when you want to go away and read the answer later |

Meadas remembers your choice for the next questions.

::: note
The assistant uses your answer to know where to look. It is no proof for a cause: this has to come from the recording. In the list of steps, your answer has the color and the sign of **Provided by a person**. Everybody in the workspace can read it, and it goes to the AI.
:::

::: tip
You are asked less often when your question says what happened, when, and what should have happened: “At 47 s the ACC is not available any more, although the road is free. Why?”
:::

## Answer what is still open {#assistant-open}

At the end of an answer, **Assumptions** and **Open points** say what the assistant did not know. When you know more, tell it:

1. Click **Answer** next to an open point, or **Correct** next to something that it has assumed.
2. Write what you know. You can do this for several points.
3. Click **Continue with my answers**.

![Two points are still open, and one of them gets an answer](assistant-open.png)

The assistant goes on with this as the next question of the [conversation](#assistant-talk). You only see these buttons at the last answer of a conversation.

## Ask about a Jira ticket {#assistant-ticket}

Is there a ticket for the problem? Then you do not have to write it again. The assistant reads the ticket first: the description, the history and the comments. Then it looks in your recording for what people have noticed, and checks their ideas.

You only see **Jira ticket** if your administrator has connected a Jira, and you are in a [team](#teams).

1. Open the recording that belongs to the ticket, and click **AI Assistant**.
2. If you have no token yet, click **Enter your Jira token to use tickets**, see [below](#my-tokens).
3. Write the key of the ticket into **Jira ticket**, such as `BRAKE-147`, or paste its link. If you have tokens for more than one Jira, always paste the whole link.
4. Click **Read the ticket**. You see its number, its title, its status in Jira, and how many comments and changes the AI gets. If you have not written a question yet, Meadas proposes one. You can change it.
5. Click **Content sent to the AI** to read the text of the ticket, as it goes to the AI.
6. Click **Ask the assistant**.

![A question about a ticket](assistant-ticket.png)

Click the number, such as `BRAKE-147`, to open the ticket in Jira. The color belongs to the status: teal when somebody works on it, green when it is done, and grey when nobody has begun. **Ask without this ticket**, the cross next to it, takes the ticket out of the question. You can also ask about [several tickets](#assistant-tickets).

![The text that the AI gets](ticket-text.png)

The first step of the answer is **Read the ticket**. Below the question are the number, the title and the status that the ticket had then. Click the number to open it in Jira. The number is also in the list of questions, so you find the answer for a ticket quickly.

![An example: an answer that has begun with two tickets](ticket-answer.png)

You can [ask more](#assistant-talk) as always: the assistant still knows the ticket.

::: note
**Everybody who can open the workspace can read the text of the ticket**, also people who cannot open it in Jira. It stays with the answer, also in the [archive](#knowledge-archive) and in the [report](#assistant-report). So first check who can open your workspace. In **Examples**, where everybody can read the questions, you cannot use a ticket.
:::

Good to know:

- **What people write is no proof.** The assistant checks it with the recording. When the recording does not show the problem of the ticket, the assistant should say so.
- **The ticket as it is now:** the assistant reads it when you ask. When somebody writes a new comment later, click **New question** and ask again.
- **Names:** the people in the ticket are only called Reporter, Assignee, Person 1 and so on. A nickname, a family name alone, or the name of a customer or a project can still be there, so read the text before you ask.
- **The background counts too:** the assistant also gets the name of the project in Jira and what Jira says about it. When the background is in another ticket, such as an epic, add it as a [second ticket](#assistant-tickets).
- **Any language:** the ticket can be in Chinese, Japanese or another language that your AI knows. The assistant should answer in the language of your question. So change the proposed question if you want an answer in another language.
- **What is left out:** pictures and other attached files, and comments that only some people in Jira may read. See also [what Meadas does with the text](#ticket-filter).
- **Meadas changes nothing in Jira.** To put the answer into the ticket, click **Report**, then **Save report**, and attach the file in Jira.

## Several issues in one ticket {#ticket-issues}

Sometimes a ticket has more than one issue, or people add another one in a comment. The AI can list them for you, and you choose what your question is about.

1. Read the ticket, as above. If you want to ask about several tickets, read all of them first.
2. Click **Find the issues**. The AI gets the text of the ticket now, before you ask your question. It can take a minute.
3. Tick the issues that you want to know more about. Meadas writes them into your question. **Solved** means that the ticket says so.
4. Read the question, and change it if you like. Then click **Ask the assistant**.

![The issues in a ticket](ticket-issues.png)

The assistant should say for each issue of the question whether this recording shows it, does not show it, or that it was not checked.

Good to know:

- **Choose only a few.** The number of steps is limited, and all issues share them. For the others, [ask more](#assistant-talk) afterwards. The assistant still knows the ticket.
- **The AI can miss an issue**, or understand one wrong. Click **Content sent to the AI** to compare the list with the ticket. You can also write an issue into the question yourself.
- **Your own text stays.** If you have written a question already, the issues are added below it.
- **With another ticket**, the list goes away. Click **Find the issues** again.
- **You do not have to use it.** Without a list, the assistant should look for all issues of the ticket itself.

## Several tickets {#assistant-tickets}

A question can have up to 3 tickets, for example when you think that they have the same cause.

1. Read the first ticket, as above.
2. Click **Add a linked ticket**, and choose a ticket that Jira links with it, or that is named in its text. For any other one, write its key into **Another ticket**, and click **Read the ticket**.
3. Click **Content sent to the AI** next to each ticket, and read the texts. To remove a ticket, click the cross next to it.
4. Click **Ask the assistant**.

![A question about two tickets](assistant-tickets.png)

The assistant reads all of them first. It should say which of the problems this recording shows, and whether the tickets seem to belong together. Meadas never adds a linked ticket by itself.

## What Meadas does with the text {#ticket-filter}

A ticket is often long and full of things that do not help. So Meadas makes the text clear before the AI gets it. It uses fixed rules for this, and no AI: it only leaves something out, and never writes a summary. The assistant writes the first summary in its answer, after it has looked at the recording.

| In the ticket | What the AI gets |
|---|---|
| Colors, headings, pictures and names of files in a text | Only the words, with “(picture)” or “(attached file)” |
| A log or code in a frame, with more than 30 lines | The first and the last lines, and lines between them with words such as “error”, “fault” or “timeout” |
| The same comment again, or a long quote of an earlier text | The newest one, and only the beginning of the quote |
| Many messages of a program that only differ in numbers, in Jira Cloud | The newest one |
| Changes that say nothing about the problem, such as the sprint or the person | Nothing |
| A very long ticket | The newest comments and changes. Several tickets share the room, and a short one leaves more for the others |

When something important is missing, write it into your question.

## My tokens for Jira, GitHub and Bitbucket {#my-tokens}

With your own token, Meadas reads tickets and source code that you can read there yourself, and nothing else. It never changes anything there. You enter a token once for each server, and Meadas takes the right one for each link.

1. Click your **name** at the top right. Next to **My tokens**, click **Enter** or **Change**.
2. Find the server in the list, and click **Enter**. When several Jira have the same address, look at the part behind the `/`, such as `jira.example.com/server01`. Each of them needs its own token.
3. Choose how long Meadas keeps the token, see below.
4. Make a token on the other server. The window says how, and the table below too. Paste it into **Token**.
5. For Jira Cloud, also check **E-mail address in Jira**. For GitHub and Bitbucket, enter **A repository that it can read**.
6. Click **Save**. Meadas tries the token. When something is wrong with it, you see why, and nothing is kept.

![My tokens](my-tokens.png)

**How long Meadas keeps it:**

| You choose | What it means |
|---|---|
| **For all my browsers, until I delete it** | You enter it only once, also for another PC and after the next sign-in. You have to agree to it, and the token must only be able to read. Jira Data Center is different, see [below](#jira-token-kept). |
| **Only in this browser, until I sign out** | You enter it again after each sign-in, after 12 hours at most, and in each browser. |

You only have this choice when your administrator has switched it on. Without it, tokens are kept until you sign out.

**What you agree to:** this server keeps your token after you have signed out. Tick **This token can only read** and **I agree that this server keeps my token**. You can take this back at any time: click **Delete**. When you think that somebody else has the token, also revoke it on the other server.

## Make a token that can only read {#read-only-token}

| Server | Where you make the token |
|---|---|
| **GitHub** | In your settings, make a **fine-grained personal access token**. Choose your repositories, and only the permission **Contents: Read-only**. Meadas does not save a classic token. |
| **Bitbucket** | In your Atlassian account, under **API tokens**, click **Create API token with scopes**. Choose Bitbucket, and only the scope `read:repository:bitbucket`. |
| **Bitbucket Data Center**: an own server | Make an **HTTP access token** with **Repository read**. |
| **Jira Cloud**: the address ends with `atlassian.net` | In your Atlassian account, under **API tokens**, click **Create API token with scopes**. Choose Jira, and only the scope `read:jira-work`. |
| **Jira Data Center**: an own server | In Jira, click your picture, then **Profile**, **Personal Access Tokens** and **Create token**. |

- **GitHub and Bitbucket:** Meadas refuses a token that can also write into the repository that you have entered. It cannot check your other repositories, so choose only the right to read.
- **Jira Cloud:** Meadas only keeps a token with scopes for all your browsers. It cannot see which scopes you have chosen, so check them yourself. Until you sign out, a token without scopes works too.
- **Jira Data Center** has no tokens that can only read. You can still [keep one for all your browsers](#jira-token-kept), but it is safer to keep it only until you sign out.

::: tip
Give each token an end date. Take a token only for Meadas, so that you can revoke it without a problem for other tools.
:::

## Keep a token for Jira Data Center {#jira-token-kept}

A token for Jira Data Center can do everything that you can do there, also change tickets. You can keep it for all your browsers, but first you have to confirm that you know this. You only have this choice when your administrator has switched it on, as for the other servers.

1. In **My tokens**, click **Enter** next to your Jira.
2. Choose **For all my browsers, until I delete it**. At first, the other choice is ticked, because it is safer.
3. Paste the token, and read **What you agree to**.
4. Tick **I understand that this token can also change tickets** and **I agree that this server keeps my token**.
5. Click **Save**.

![A token for Jira Data Center that Meadas keeps](jira-token-kept.png)

Meadas only reads with this token. But somebody who controls the whole server could change tickets in your name. If you do not want this, choose **Only in this browser, until I sign out**.

## How your tokens are protected {#my-tokens-safe}

- **Encrypted:** the server keeps no token as plain text. The key is not in the database, so a backup of the database opens no token.
- **Not visible in Meadas,** also no administrator and not you. You only see its last 4 characters. But somebody who controls the whole server could get it.
- **Only for you:** Meadas uses it when you read a ticket or import source code. It goes only to its own server, never to the AI. For a Jira token with scopes, this is the address `api.atlassian.com` of Atlassian.
- **It does not stay forever:** Meadas deletes a token that you have not used for 90 days, and all your tokens when your account is switched off.

**Enter it again** next to a server means that Meadas cannot open the token any more, for example because your administrator has changed the key, or there is a new text that you have to agree to. **No longer used** means that your administrator has removed the server. Then click **Delete**.

## See how far it is {#assistant-progress}

The list of files shows where the assistant works, for everybody in the workspace. Administrators see it in every workspace that they open.

![The assistant works on one recording, and waits in another one](assistant-working.png)

- **AI Assistant: step 4, Bob Example** means that Bob has asked, and that the assistant is at its fourth step. Click it to open the recording with this question and its steps. Hold the mouse on it to read the question.
- **AI Assistant: paused** means that this person uses a personal token, and has closed the recording. It goes on when this person opens it again.
- **AI Assistant asks Bob Example** means that the assistant [waits for an answer](#assistant-back) of Bob. Only Bob can give it.

Everybody in the workspace can read the steps and the answer. Only the person who asked can click **Stop** and **Continue**.

## Ask more {#assistant-talk}

You can go on as in a chat, for example “What evidence supports this?”, “What about the rear wheels?” or “Are you sure?”.

1. Write into the field below the answer.
2. Press `Enter`, or click **Ask**. `Shift` `Enter` begins a new line.

![A second question about the same answer](assistant-talk.png)

The assistant knows the questions and answers before, and all of its steps. So it does not have to find everything again, and you can write “it” or “there”. When it relies on a step of an earlier answer, this step says **from an earlier question**.

- The next question uses the same knowledge, the same source code and the same **Look only in**. To change them, click **New question**.
- It sees which signals and which time you look at now. So you can zoom to another place and ask “And here?”.
- Of the answers before, you see the short text. **Show the whole answer** opens the causes and the steps.
- Wait for an answer, or click **Stop**, before you ask the next question.
- For another topic, click **New question**. A long conversation costs more tokens, and the assistant only gets the newest parts of it in full.

In the list on the left, a conversation is one line, with the number of its questions.

## Delete questions {#assistant-delete}

- **One question:** click the bin next to the question. The others of the conversation stay.
- **The whole conversation:** point at it in the list on the left, and click its bin.

This cannot be undone. You can delete your own questions. Who can edit the workspace can also delete those of others. A [case](#knowledge-case) that was written for an answer stays.

## Read the answer {#assistant-answer}

An answer is often longer than the panel. Click **More room for this panel** at the top right of the panel. The panel becomes larger, and a small graph stays above it. **Back to the usual size** goes back. This works for all panels below the graph.

| Part | What it says |
|---|---|
| At the top, in color | The answer in short |
| **Possible causes** | The most likely one first: **Likely**, **Possible** or **Less likely**. The label is before each cause: the more bars it has and the stronger its color, the more likely the cause is. This is what the AI believes, not a calculated number |
| **Next steps** | What you can do in Meadas with one click: **Show in graph**, **Search events**, **Add bookmark** or **Create signal** |
| **Logic in the code** | Only with [source code](#assistant-code): which of its conditions were true |
| **Origin of the value** | Only with source code: which of all places in the software can have set a state |
| **Requirements** | Only when it has checked [requirements](#assistant-requirements): which of them this recording meets |
| **Rule and recording** | Only with source code: every time when the car did not follow a rule from the software or its requirement |
| **Fixes** | What to change on the vehicle, in the software or in the DBC file |
| **Further tests** | What to measure or check next |
| **Assumptions** | Only when it has taken something for granted that your question does not say. You can [correct it](#assistant-open) |
| **Open points** | What the assistant could not check. When you know it, you can [answer it](#assistant-open) |
| **For the next time** | Rules and terms that the assistant proposes: what others should know from this answer, see [Keep what you have learned](#knowledge-learn) |
| **Steps of the assistant** | Every step with its result |

**The colors say where something comes from.** They are the same for the steps and for numbers such as `E4`:

| Color | Source |
|---|---|
| Teal | **This recording**: measured or calculated in the open files |
| Violet | **Knowledge**: documents, solved cases, rules, skills and tickets |
| Dark pink | **Other recordings** of the workspace |
| Olive | **Source code** |

So you see at once what a cause stands on. A cause with only a violet number comes from the knowledge of the team, and no step in this recording is named for it. In the list of steps, the numbers with a colored background are those that the answer relies on.

1. Click a number such as `E4` next to a cause. The step opens that the cause relies on.
2. Click a time in this step to see it in the graph, or a source such as a document to read the passage.
3. Below the answer there are questions that you can ask next, such as **What other causes are possible?**. Click one to write it into the field. You can change it before you click **Ask**.
4. When you know what it really was, say so, see [Confirm the cause](#assistant-confirm).
5. When a cause is wrong, tell the assistant, see [When a cause is wrong](#assistant-wrong).

Next to the question, you see whether people have checked the answer: **Not confirmed**, **Confirmed**, **All causes incorrect** or **No case needed**.

::: note
The assistant can be wrong and still sound sure. Check the steps before you change something on a vehicle.
:::

Everybody who can open the workspace can read the questions and answers of a recording. Everybody in a team can go on with a conversation. Only the person who asked can stop or continue a question.

## Tested causes {#assistant-tested}

A cause can sound right and still be wrong. So the assistant tests its causes with the recording, and Meadas counts: was the cause there each time when the problem began, and how often was it there without the problem? The label next to a cause says what came out. Click it to open the test.

![The first cause fits, and the second one does not](assistant-test.png)

| Label | What it means |
|---|---|
| **Fits, begins first** | The cause was there each time when the problem began, and as long as the problem. It also began clearly before it. This is the strongest result |
| **Fits, same time** | The same, but both began at the same time. The bus sends one message after the other, so nobody can tell which was first. It can also be another effect of the real cause |
| **Fits** | It was there each time, but nobody can say what began first, for example because it began in another order each time |
| **Begins later** | It was there each time, but it began clearly after the problem. So it is rather another effect than the cause |
| **Can have started it** | It was there each time when the problem began, but the problem went on without it |
| **Fits only partly** | The problem was also there without it. So it is not the cause, or not the only one, or the test has also found another problem. Click the label to see the times without it |
| **Not conclusive** | It was there nearly the whole time, also without the problem. It can still be the cause, but this test cannot show it |
| **Does not fit** | It was missing nearly every time. The answer can only call it **Less likely** |
| **Not tested** | The problem was not in the part of the recording that was tested |

No label means that nobody has tested the cause, for example because the recording has no signal for it.

In this picture, the ACC reports a fault. The radar has failed at the same time, and an engine warning lamp is on later in the drive. The test shows that the lamp has nothing to do with it. The radar **Fits, same time**: its failure and the fault of the ACC come only 0.001 s apart, and this says nothing about which one was first.

**Can have started it** can also have the words **begins first** or **same time**.

::: note
**Fits** is no proof, also not with **begins first**. Two problems with the same cause also go together. Ask yourself whether the cause can really do this.
:::

Meadas also checks the numbers and names in the answer. When the assistant writes one that no step has, it has to correct it. If this does not help, the answer says **No step of the assistant has “1.7 bar”. Please check it yourself.**

## Make a report {#assistant-report}

The report has everything on one page: for a ticket, an e-mail, a meeting or paper.

1. Click **Report** next to the question. Meadas reads the curves, which can take a moment.
2. Click **Save report** to get one file. It opens in every browser, also without Meadas.
3. Or click **Print**. To get a PDF, choose “Save as PDF” as the printer.

![The report of an answer](assistant-report.png)

| Part | What it says |
|---|---|
| At the top | The recording, who asked, and whether people have confirmed the cause |
| The colored field and **Possible causes** | The answer and its causes, with the same labels and colors as in the tool. What was the real cause is first, what was ruled out is last |
| **Curves** | The signals that the assistant wants to show, and the events that its causes rely on. Found events are shaded. The table below has the lowest and highest values of this part |
| **Fixes**, **Further tests**, **Open points** | The same as in the answer |
| **Steps of the assistant** | Where the assistant has looked, then every step with its result. A click on `E4` next to a cause goes to this step |

There are up to 4 pictures with up to 8 signals each. **Open the recording in Meadas** only works for people who can open the recording. An answer in the [archive](#knowledge-archive) has a report too, but without curves, because its recording is gone.

::: note
The report has names of people, files and signals. Lines of the source code are left out, but the assistant can speak about them in its texts. Read it before you send it to somebody outside of your team.
:::

## Confirm the cause {#assistant-confirm}

The assistant only learns from what people have confirmed. One click is enough, you do not have to write anything.

1. Click **This was it** below the cause. Meadas saves a [case](#knowledge-case) in the knowledge: your question, the cause, the steps that prove it, and the [pattern](#knowledge-pattern) if there is one.
2. That is all. Go on with your work. The AI reads the whole conversation now, and writes better texts for the case. This can take a minute or two.

**Undo** next to the name of the case takes it back.

**It was something else?** Write a few words into **Other cause** below the causes, for example “the tire was worn, a new one has helped”, and click **Save**. When you have already told the assistant in the conversation what it was, your words are in the field.

Now the cause says **This was it**, with a link to the case. The next question finds this case. When it has a pattern, Meadas searches your 100 newest recordings for it at once, and later every new one. So you see whether the problem was there before.

**When you have a minute, read the case.** You have said what the cause was, but nobody has read the text yet. So the case says **Not reviewed**, and the assistant knows this too.

![A case that one click has made](case-click.png)

- Click **Confirm text** when it is. The mark goes away.
- Or click **Edit text**, change what is wrong, and click **Save**.

**In the form,** you can change everything:

![The form of a case, after the AI has written it](case-form.png)

1. **Write it with AI** lets the AI read the conversation again. What you have typed counts more than what the assistant has said. So write down first what you know better, for example what the workshop has found. **Undo** brings back what was there before.
2. **What proves it** has the steps that stay with the case. Take out what does not matter, or click **Choose from all 3 steps of the conversation** to add others. **Result** shows what a step has found.
3. Check the pattern, and enter tags.
4. Below **Related knowledge to save**, the AI proposes rules and terms. Tick those that are right. They are saved together with the case.

![Below the case, the AI proposes rules and terms](case-more.png)

**Do not forget it.** As long as nobody has said what it was, you see this:

- Meadas asks you, see [below](#assistant-ask-back).
- The answer says **Not confirmed** in the list on the left.
- The list of files says **1 answer not confirmed** next to the recording, for everyone who can edit the workspace. Click it to open the answers.
- The [overview](#knowledge-overview) of the knowledge lists these answers.

When you confirm a cause, the other answers of the same conversation do not wait any more.

Was the answer not about a problem? Then click **No case needed** above the causes. **Undo** takes it back. When somebody deletes the case, the answer is not confirmed again.

## Meadas asks what it was {#assistant-ask-back}

Often you only know the cause days later, when the car was in the workshop. So Meadas asks you. The question is above the list of files, and below a new question to the assistant.

![Meadas asks for the cause of an earlier problem](ask-back.png)

| Click | What happens |
|---|---|
| One of the causes | It is saved as a case, as with **This was it** |
| **Save**, after a few words in **Other cause** | The same, with your words as the cause |
| **Still unknown** | You will be reminded again in one week |
| **Not applicable** | It was not about a problem. Meadas does not ask about it again |
| The cross | Closes it for now |

Meadas only asks who has asked the assistant, and for one answer at a time. Then it leaves you alone for 12 hours. It asks from 12 hours after the answer on, for 90 days, also when the recording was deleted meanwhile.

## When a cause is wrong {#assistant-wrong}

You have checked a cause, and it was not the reason? Say so. Then the next question about this recording looks for others.

1. Click **This was not it** below the cause.
2. Write how you know it, for example “The tire is new”. You can also leave this empty.
3. Click **Rule out**.

![A cause was wrong](assistant-wrong.png)

The cause is crossed out, with your name and your reason, also in the [report](#assistant-report). **Undo** takes it back. Then ask again, below the answer or with **New question**. The assistant only knows this for the same recording, because the same cause can be right in another one.

When all causes are wrong, the question goes to the [open questions](#knowledge-questions). Everybody who can edit the workspace can rule out causes.

## Check requirements {#assistant-requirements}

The assistant can tell you whether a recording meets the requirements of your project. It does not need the source code for this.

**Before the first question,** somebody adds the requirements once, see [Add requirements](#knowledge-requirements). Then:

1. Open the recording, and click **AI Assistant**.
2. Choose the tags of your vehicle and version under **Knowledge for**.
3. Ask with the IDs, for example “Does this drive meet BRK-12 and BRK-14?”. You can also ask without an ID, such as “Does the brake light work as required?”.
4. Look at **Requirements** in the answer.

![Four requirements were checked: one is not met](assistant-requirements.png)

| It says | What it means |
|---|---|
| **Not met** | At least once, it was not as the requirement says, also for a short moment. Click a time to see it in the graph |
| **Met** | The situation was there, and it was right each time. This is only true for this recording |
| **Not tested** | The situation of the requirement was never in this recording, or not for long enough. So you do not know |
| **Cannot be checked** | A signal is missing. The text says which one to record |

The gray text is the requirement, exactly as it is in your file. Below it is what was checked:

- **Checked when** is the situation, for example `BrakePressed == 1`. **Always** means all the time.
- **Must be true** is what has to be right in this situation, and how much time there is for it. After a situation has begun, there is always at least 0.1 s, because signals do not come at the same moment.

::: note
The AI has turned the text into these conditions, and it can misunderstand it. Always compare both before you say that a requirement is met or not met. Look at the limits, the units and the time.
:::

- Click the ID to open the requirement in the **Knowledge**. **Draft** or **Rejected** next to it is its status in your file.
- Each check of a requirement is one of the 12 steps of a question. Ask about 5 at a time, then ask the next ones below the answer.
- This does not replace a test of your project. It shows quickly where to look.

**You do not have to ask for requirements.** Meadas searches them at the beginning of every question, also of “Why does the front left wheel lock?”. So the assistant knows what the vehicle has to do, and can say whether something is a fault, or meant to be like this. You see it under **Steps of the assistant**, as the step **Search the requirements** with the IDs that were found:

![Meadas has searched the requirements before the first step of the assistant](assistant-requirements-searched.png)

- When your question or your [ticket](#assistant-ticket) has IDs, it finds these requirements, 10 at most.
- Without an ID, it finds up to 5 with the words of your question and the title of your ticket. It compares only words. So write “brake light” and not only “it”, in the language of your requirements.
- **none with these words** means that nothing fits. The assistant can still search with other words. When you ask on below an answer, the step is only there if it finds a new one.
- It does not count as one of the 12 steps. It is only there when the workspace has requirements for the tags under **Knowledge for**.
- The assistant decides which ones matter. One that was found is not checked yet: only those under **Requirements** in the answer are.

## Debug with the source code {#assistant-code}

A recording shows what has happened. The software of the control unit says why. Give both to the assistant: it searches the code like a colleague in an editor, and Meadas checks the conditions of the code with the recording. So you see whether it is a fault in the software, and in which line.

The code belongs to a workspace, like the recordings. Import it once, and use it with all recordings there. You need the right to edit the workspace. Only people who can edit it see the code. To try it first, use the [sample software](#samples-code) in **Examples**: there is nothing to import.

**Import the software once:**

1. Click **Source code** above the list of files, or in **AI Assistant**.
2. Click **Import a folder**, and choose the folder of the project. **Import a ZIP file** does the same with a ZIP.
3. Enter **Project** and **Version**. Take the version that was in the vehicle when it was recorded.
4. Click **Import**. Keep the page open until it says that the version was imported.

![Before the import](code-import.png)

Files that are no source code stay on your computer, and so do files whose names say that they have passwords or keys in them. Meadas only reads the code as text. It never builds or runs it. The files of a version do not change: import the next one with another **Version**.

**Import it from GitHub or Bitbucket:** a repository often has the projects of many control units. You choose only the folders and files that you need.

1. Click **Source code**, and then **Import from GitHub or Bitbucket**.
2. Copy the address of the repository from your browser into **Address of the repository**. The address to clone it works too. The link of a folder works too: this folder is then already ticked.
3. For another version, enter **Branch, tag or commit**. For a private repository, enter a **Token**, or save it once under [My tokens](#my-tokens) and leave the field empty.
4. Click **Show the folders**.
5. Click a folder to open it, and tick the folders or files of your control unit. For a file, a click on its name is enough. A tick also takes everything inside, and you can take single folders and files out again. Tick folders with shared headers too. **Find a file or folder** searches in a large repository.
6. Leave out what you do not need, for example tests: point at a folder or file and click **Exclude**. See below for rules.
7. Check **Project** and **Version**, and click **Import**. Keep the page open until it says that the version was imported.

**Next time, choose instead of typing:** click the empty field **Address of the repository**, or the arrow in it, to see the repositories that you have used before. Click one: Meadas also fills in the version that you entered last. **Branch, tag or commit** has the same arrow, with the versions of this repository that you have used. Type a few letters to find one, or enter something new. The cross removes a repository from the list.

![Repositories that were used before](code-history.png)

Only you see this list, and it is the same on every PC. Tokens are never in it. To enter a token only once, save it under [My tokens](#my-tokens).

![Choosing the files of a repository](code-repository.png)

**Rules for many files at once:** next to the tree, you can say which of the ticked files are imported.

- **Include only:** only files that fit are imported, for example `*.c, *.h`. Empty means all files.
- **Exclude:** files that fit are left out, for example `test, *.xml`. This is stronger than **Include only**.
- **File types:** click a type to leave out all its files. Click it again to take them back. Each type has the same color and letters as in the tree.

| You write | It fits to |
|---|---|
| `*.xml` | all files that end with .xml |
| `test` | all folders and files with exactly this name, and everything in these folders |
| `libs/old` | this folder only, from the top of the repository |
| `libs/**/gen` | all folders `gen` somewhere inside `libs` |

Press Enter or type a comma after each rule. The number next to it says how many of the ticked files it fits to: 0 often means a typing error. In the tree, a file that is left out is crossed out, and says which rule did it. Click **To import** to see only what will be imported.

As **Version**, Meadas suggests the tag, or else the day and the number of the commit. The next version is a new import: enter its tag under **Branch, tag or commit**, and tick the same folders. Enter the same rules again too.

**Submodules:** some folders of a repository are repositories of their own. In the tree they say **submodule**, with the first 8 characters of the commit that the repository uses, for example **submodule @ 9d2f60ab**. Meadas takes exactly this version. Point at it to see its address and the whole commit. You use submodules like other folders.

**A submodule that you cannot open:** it is in the tree too, and says **Cannot be read**. A message below the tree says why. Often it is a repository of another team, and your token may not read it. Then enter a second token there:

1. Create a token for the repository of the submodule. The message has its address. If you may not open this address in your browser either, ask its owner for access first.
2. Enter it in the field **Token for ...** under the name of the submodule.
3. Click **Read again**. The folders of the submodule are now in the tree, and what you have ticked stays ticked.

![A submodule of another team, which needs a token of its own](code-submodules.png)

One token is often enough: Meadas also tries it for the other submodules on the same server. You can also import without the submodule. Its files are then missing in this version.

::: tip
**How to get a token:** in GitHub, create a **fine-grained personal access token** in your settings, for this repository and its submodules only, with **Contents: Read-only**. In Bitbucket, create an **API token** with the scope `read:repository:bitbucket`, or an access token of the repository if it has no private submodules. App passwords do not work. In a Bitbucket on an own server, create an **HTTP access token** with **Repository read**. Meadas uses the token for this import only, and does not keep it. If you want it to, see [My tokens](#my-tokens).
:::

**A Bitbucket on an own server** (Bitbucket Data Center) works in the same way. Its addresses look like `https://bitbucket.example.com/scm/project/name.git`. An administrator has to allow this server once.

You do not see the button? Then your server does not allow it. If a message says **Only repositories on ... can be read**, ask your administrator to allow the other server. Until then, import a folder or a ZIP file instead.

**Change a name:** click the pencil next to a project or a version, enter the new name, and click **Rename**. A project gets the new name in all its versions. It stays shared, and the variables keep their signals. Older answers of the assistant still show the old name. You must be able to edit the workspace where it was imported.

**Use it in more than one workspace:** you do not have to import it again.

1. Open a recording in the workspace that needs the software, and open **AI Assistant**.
2. Under **Source code**, choose the software under **In your other workspaces**.
3. Meadas says who can read the code then. Click **OK**.

The window **Source code** has the same choice: **Use from another workspace**.

![Software of another workspace, without a second import](code-elsewhere.png)

You can also do it from the other side: click **Source code** in the workspace where it was imported, click **Share** next to the project, and choose the other workspace.

![Sharing a project with another workspace](code-share.png)

Now everybody who can edit the other workspace can read the code there, and ask the assistant about it. This is true for all versions of the project, also for those that you import later. You must be able to edit both workspaces.

- The code stays in its own workspace. Only people who can edit that one can import and delete versions, or choose the signal of a variable. What they choose counts everywhere.
- To stop it, click the cross next to the name of the workspace. The other workspace can also stop it: click **Stop using it here**. Answers of the assistant stay there, but the people do not see the code in them any more.
- When you delete a version, it is gone in all workspaces.
- When you move a recording to a workspace that does not have the code, the assistant cannot use the code for it there.

**Ask about the recording:**

1. Go to the place in the graph where something is wrong.
2. Open **AI Assistant**, and click **Choose the software** next to **Source code**. The list has all versions of each project, and when they were imported. Choose one. The software is not there? Click **Import other software** at the end of the list.
3. Say what you have seen and when, for example “The camera works. Why does the FCW report a fault from 60 s on?”.
4. Click **Ask the assistant**.

**More than one project:** a problem can be between two control units, or the software is in several repositories. Choose the first project under **Source code**, and then click **Add another project** for the next one. A question can use up to 5 projects, with one version of each. Click a project to change its version. **Ask without …**, the cross next to it, takes it out again.

![Two projects for one question](assistant-projects.png)

The assistant searches all of them. In the answer, each place begins with the name of its project, for example `Radar_control/Radar.c:14`. Only add what the question needs: more code makes the search slower, and the AI has to find the right place in it.

![The answer with the conditions of the code](assistant-code.png)

The answer has two more things:

- Below a cause, you see where it is: **Software**, **Calibration**, **Vehicle or wiring**, **Bus or database** or **Works as designed**. Click a place such as `Fcw/Fcw.c:10` to read this line. This also works for a place in the text of the answer.
- **Logic in the code** lists the conditions that have decided. Meadas has calculated them with the samples of the recording, not the AI:

| Word | What it says |
|---|---|
| **True**, **False** | The condition at this moment, with the values of its signals. Click a time to see it in the graph |
| **Unclear** | It changes right at this moment. The control unit can have seen the value before or after |
| **Unknown** | The recording does not have this variable. Record it the next time, for example with XCP |

::: note
Check the lines before you change the software. The values of constants are from the code: a calibration in the vehicle can be different. The assistant can also translate a condition in a wrong way, so compare the line with the signals below it.
:::

**From the answer to the code:** each piece of code in the answer has the same colors as in an editor. The line above it says in which file it is.

1. Click a number such as `E4` next to a cause. The step opens, with the code that the assistant has read.
2. Click **Open in the code** above the lines. The window **Source code** opens at this place, and the lines are marked.
3. To go to one line, click its number.

![The code that the assistant has read](assistant-code-step.png)

When a step compares two versions, new lines are green and have a **+**. Lines of the old version are red and have a **-**. You cannot open these from here: click **Show all changes since** below them.

**When several places set the same value:** a state such as “FCW is active” is often set at many places in the software, one for each scenario. Then ask for the place, and name the moment when the state changes: “The FCW warns at 53.7 s, but nothing is ahead. Which place in the software has set it?”

![All places that can have set the state](assistant-setters.png)

Meadas looks up all places that set it, so the assistant cannot stop at the first one that looks right. **Origin of the value** shows each of them, with the conditions to get there:

| Word | What it says |
|---|---|
| **Can have set it** | Nothing in the recording speaks against this place |
| **Unknown** | The recording does not have all of its variables, and the others fit. The line says which one to record |
| **Ruled out** | At least one of its conditions was false at this moment, or they were not true together |
| **Not checked** | The assistant has not checked this place. Ask again, and name it |

The line above says how many are left. When only one **Can have set it** and all others are **Ruled out**, it is very probably this place. Otherwise record what is **Unknown**, and ask again. Places that set another value are in the last line.

::: note
Meadas does not see everything that sets a variable: a value that is written through a pointer, or copied together with others, is not in the list. When all places are **Ruled out**, look for such a line, and check the version of the software.
:::

**When you do not know the time of the problem:** ask about the whole recording, for example “Does the FCW ever report a fault when it should still work?”. The assistant takes the conditions from the code, or from the requirement in its comments. Then Meadas compares them with what was recorded, from the first to the last second.

![Every time when the recording does not follow the rule](assistant-rule.png)

**Rule and recording** in the answer has the rule, and says whether it is from **The code** or from **The requirement**. Below, it lists each time when the car did not follow it. Click a time to see it in the graph, with all signals of the conditions:

| Word | What it says |
|---|---|
| **Against the rule** | It has happened, but the conditions say no |
| **Missing** | The conditions say yes, but it has not happened |

- **The recording always follows the rule**: the conditions explain everything in this recording.
- When it always follows the code, but not the requirement, the fault is in the software. When it does not follow the code, another place sets the state, or the vehicle has another version or calibration.
- **Neither of them was ever true**: this drive says nothing about it. Use a recording in which it happens.
- When a variable was not recorded, or a message was lost, Meadas says for how long it is **not known**. This is never counted as a fault.
- Very short differences are left out, because the bus always tells of a decision a bit later.

**Read the code yourself:** click **Source code** and a version. Search for a signal, a function or the ID of a message, such as `FCW_Status`, `Fcw_*` or `0x501`. Functions that write the signal come first, and are marked with **writes**. What you have searched is marked in the list and in the code. This also works without an AI.

Without a search, you see the files in their folders. Click a folder to open it, and a file to read it. Letters and colors show what a file is:

| Letters | Color | Files |
|---|---|---|
| **C**, **C+** | blue, pink | Code in C and in C++ |
| **H**, **H+**, **I** | purple | Headers and other files that the code includes |
| **<>**, **DB**, **A2** | green | Descriptions: XML, DBC and A2L |
| **{}**, **Y**, **=** | yellow | Settings: JSON, YAML, INI and CFG |
| **PY**, **M**, **S**, **RS**, **J**, **C#** | orange | Other languages: Python, MATLAB, assembler, Rust, Java and C# |
| **MK**, **LD** | red | Files that build the software, such as `Makefile` |
| **T** | grey | Texts |

![The search in the source code](code-search.png)

**The code next to the graph:** click **Show it next to the graph** at the top right of the window. Now you see the curves, the answer of the assistant and the code at the same time. Move P1, and the values in the code change with it. Drag the line between the graph and the code to change the width.

![The code next to the graph](code-beside.png)

- Meadas remembers this choice. **Show it in a window** goes back to the window.
- This needs a window of the browser that is at least 1,100 pixels wide. In a narrow one, the code is over the graph as before.
- The keys belong to the part that you have clicked last: the graph or the code.

**More room for the code:** click **Full screen** at the top right of the window. `Esc` or the same button goes back, and the window stays open.

**Go on where you were:** close the window whenever you want. **Source code** opens it at the same place again, until you close Meadas or load it again. **All versions** goes to the list with the other versions.

The code has colors, as in an editor: for comments, texts, numbers, functions, and constants such as `ASSIST_ACTIVE`. Move through it like this:

| To do this | Do this |
|---|---|
| See what a name is | Click it. On the left, you see where it is defined, and each line that uses it. All of them are marked in the code |
| Go to the definition | Hold `Ctrl` (`⌘` on a Mac) and click the name |
| Go back | Click the arrow above the code. The other arrow goes forward again |
| Find a text in this file | Press `Ctrl` `F` (`⌘` `F` on a Mac), or click the magnifying glass above the code. `Enter` goes to the next place, and `Shift` `Enter` to the one before. `Esc` closes the search |
| Go to a line | Press `Ctrl` `F`, and enter a colon and the number, such as `:120`. Then press `Enter` |
| Go to a function of this file | Choose it in the list above the code |
| Search again | Click the cross next to the name |
| Copy code | Mark it with the mouse, and press `Ctrl` `C`. `Ctrl` `A` marks the whole file. The numbers of the lines are not copied |
| Work without a mouse | Press `Tab` until the code has a frame. The arrow keys then go from name to name. `Enter` shows where it is used, and `Ctrl` `Enter` goes to its definition |
| Read long paths in the list | Drag the line between the list and the code. Double-click it for the usual width. Meadas keeps the width, also for **Compare** |

![A name in the code, with its definition and its uses](code-names.png)

**only in** next to a name says where it has this meaning. Two functions can each have their own `Ttc`, and Meadas does not mix them. **writes** marks the lines where it gets a value.

**See the values of the recording in the code:** switch on P1 in the graph, and put it on the moment that you are interested in. Then open the code next to the recording. At the end of a line, you see which value its variables had at P1, as in a debugger.

![The code with the values at P1](code-values.png)

For this, Meadas must know which signal a variable is. A click on the variable shows it on the left:

| Text | How Meadas knows the signal |
|---|---|
| **Defined in the code** | The software sends or receives the signal with this variable. The place is next to it |
| **The recording has a signal with this name** | For example a variable that was recorded with XCP |
| **Confirmed by** | Somebody of your team has chosen it |

When nothing is there, or the wrong signal, tell Meadas once:

1. Click the variable in the code.
2. Click **Choose its signal**, or **Choose another signal**.
3. Enter a part of the name of the signal, and click it in the list.

This counts for the whole project, also for its next versions and in every workspace that uses it. The assistant uses it too. **Delete this link** takes it back. You need the right to edit the workspace where the code was imported.

**From a signal to the code:** right-click a signal in the graph, and click **Show in the source code**. The code opens with its variable: which lines write it, and which ones use it. When Meadas does not know the variable, it searches for the name of the signal.

![The properties of a signal, with the way to the code](signal-in-code.png)

**Compare two versions:** “With version 2.3 it still worked.” Then look at what has changed since then:

1. Import both versions with the same **Project**.
2. Click **Source code**, and then **Compare** next to the newer version.
3. Choose the older one under **Compared with**.
4. Click a change on the left. The old lines are red with a **-**, the new ones are green with a **+**.

![What has changed between two versions](code-compare.png)

Changes with signals of this recording are at the top, because you can check them right here. The list has functions, constants with their old and new value, and what is outside of functions. Changes of only comments or spaces are not in it. **Whole file** shows all changes of this file, and **Open in the code** goes to the new lines.

The assistant can do this too. Choose the newer version under **Source code**, and ask for example: “FCW_Status is Fault from 60 to 66 s. This was not so with version 2.3. Which change is the reason?” It looks through the changes, and Meadas compares the old and the new conditions with the whole recording. **Rule and recording** then says **The version before**.

The bin deletes a version. The answers stay, but without the code in them.

**You cannot choose your software?** Look at the line **Source code** below the question:

| What you see | What to do |
|---|---|
| **On this server, the assistant may not read source code** | Ask your administrator to allow it. Nobody can choose software before that |
| **Source code is only sent with the Meadas token** | You use a [personal token](#ai-token) or the token of your team. If your team uses the [Meadas token](#ai-token-server), select it next to **AI**. Otherwise ask a manager of your team |
| **This is sample software** | You are in **Examples**, where nobody can import. Open a recording in your own workspace |
| Your software is not in the list | Click **Import other software** at the end of the list. The list also has the software of your other workspaces, if you can edit them |
| The line is not there | You can only view this workspace. Ask somebody who can share it for the right to edit |

## What the assistant can do {#assistant-steps}

First, Meadas looks at the places where everybody looks first: what has changed at the time that your question names, the trouble codes, and the health of the bus. These steps say **Always checked first**, and do not count. So name the time in your question if you know it, such as “at 60 s” or “from 70 to 80 s”. Without one, a part of up to 30 s that you see in the graph counts.

Then the assistant chooses from these steps, at most 12 for a question. If its answer needs a correction, it can take up to 3 more:

- read your [Jira tickets](#assistant-ticket), if you have chosen some. These are always the first steps, and do not count as one of the 12
- search the [requirements](#assistant-requirements) of the workspace, if it has some. Meadas does this by itself at the beginning of every question, and it does not count as one of the 12
- use a [skill](#knowledge-skills): the method for this kind of problem. This does not count as one of the 12 steps, and a question can use up to 3 skills
- search the knowledge of the workspace
- check a [requirement](#assistant-requirements) of the knowledge on the whole recording
- find signals by their names, messages and comments
- read a solved case with the steps that have proved it, and do the same steps in your recording
- minimum, maximum, mean and states of signals, also for a part of the time
- see how a value goes at a moment: does the pressure in the brakes rise or fall while the wheel locks?
- list when a state changes, for example when the ACC goes from standby to active
- compare a moment with the time right before it, for all signals of the recording. So it also finds a cause that nobody has asked for, such as a blind radar. In a recording with more than 2,000 signals, it first chooses which ones to compare
- compare all the time in which something happens with the rest of the recording, for all signals: what goes with it? What clearly begins before it is in a list of its own, because only this can be the cause. What begins at the same time is in another list
- check the sensors for the speed of the wheels and the car, the acceleration, the yaw rate and the steering: do they fit to each other, and can a real wheel do this? When a wheel seems to stop from one moment to the next, its sensor is wrong. Meadas looks at this by itself at the beginning, and only shows it when something cannot be right
- search events, and read the values of other signals during them
- [test a cause](#assistant-tested): was it there each time when the problem began, and how often without the problem?
- calculate with signals, and compare one with another: when is a wheel 8 km/h slower than the car?
- search for the same in up to 10 other recordings of the workspace, those of the same [folder](#folders) or with the same tags first
- compare the values of a signal with those in up to 10 other recordings: is this normal for your vehicle? When 3 or more recordings of the same folder or tags have this signal, only these count
- find out whether a signal vibrates, and how often in a second
- with [several files in the window](#two-files): find signals in all of them, and compare whether two files say the same, also with other units and with a delay
- read **Bus health** and the trouble codes of **Diagnostics**
- with [source code](#assistant-code): search the code, read functions, check their conditions with the recording, find out which of several places has set a state, and compare it with an older version. A question can then have 16 steps

![The step “What goes with it” has found that the ACC brakes, and not the driver](assistant-together.png)

In this picture, the question was what else is different whenever the car brakes. The step has compared the 4 times with the rest of the drive. The first list has the signals that begin before the car slows down, and the next one those that begin at the same time. Step **E3** says that the assistant has worked with a skill of the team. What goes together is no proof: it says where to look next.

After each step it notes for itself what speaks for and against each cause. It works with the original samples. It does not look into the internet, and it changes nothing: only you add a signal, bookmark or case.

**What is sent to the AI:** your question, the text of the [tickets](#assistant-ticket) if you have chosen some, the results of the steps, and the names, messages, units, comments and states of signals. Results are for example a maximum with its time, the lowest, highest and mean value before and during a moment, how a value goes there in a few words, such as “rises to 52 at 66.31 s, falls to 39.8 at 66.51 s”, the times of events and of changes of states, faults on the bus, trouble codes, and passages of your knowledge with their titles, domains and tags. Of other recordings, the results are sent, how long each is, and whether it is in the same folder or has the same tags, but never the names of folders and their tags. Of a solved case, these are also the steps that prove it. Of your [skills](#knowledge-skills), the titles are sent with their tags, their domains and **When to use it**, and the whole text of those that it uses. When you click **This was it**, **Write it with AI** or **Find rules and terms**, the whole conversation is sent again, with what you have typed. When you click **Propose a skill**, the conversations of the chosen answers are sent, with the cases that belong to them. Causes that were ruled out for this recording are sent with their reasons. The texts of bookmarks are sent too, the names of automatic checks that have found something, and solved cases whose pattern is in the recording. When you choose a version under **Source code**, the parts of the code that it searches and reads are sent too, with the names of these files, and also those of the older version when it compares both. Such a text has at most 8 points of a curve, from a time of up to 30 s. **Never** whole curves, single frames, names of recordings, or who you are. Under **Steps of the assistant** you see the exact text of each result.

With **Look only in** you limit which messages the assistant may see: `ESP*, CAN 1` only uses these, and `-Diag*` leaves these out. Write names of messages or channels, not of signals. Meadas keeps this for all recordings, so check it before you ask about another one. When nothing in the recording fits, Meadas tells you, and the question is not asked. The answer and **Save report** show what was in this field.

# Knowledge {#knowledge}

Collect what your team knows in the workspace. Everybody there can search it, also without an AI, and the [assistant](#assistant) uses it and names its sources.

![The knowledge of a workspace](knowledge.png)

Open it with **Knowledge** in **AI Assistant**, or with **Knowledge** under **Share** of the workspace.

| Click | To add |
|---|---|
| **Add documents** | Specifications, test procedures or manuals as PDF, Word (.docx), Markdown or text. [Requirements](#knowledge-requirements) as Excel (.xlsx) or CSV |
| **Add a folder** | All documents in a folder on your computer, including subfolders |
| **New case** | A solved problem: what happened, why, and how you know it, see [A good case](#knowledge-case) |
| **New rule** | A limit or something that is good to know, such as “The supply voltage must stay above 11 V” |
| **New term** | An abbreviation or a technical term, such as “EBA” |
| **Skills**, then **New skill** | How your team looks for the reason of a kind of problem, see [Skills](#knowledge-skills) |

Not sure which one? See [Case, rule or skill](#knowledge-which).

- Type words into the search to find the passage, with its page or chapter. Click it to read it in its document. The search can also find passages with a similar meaning, even in another language. While the server prepares new passages, you can already find them by their words. **All entries** goes back to the list.
- Click **Documents**, **Cases**, **Rules**, **Terms** or **Skills** in the row with the numbers to see only these. The first row has the [domains](#knowledge-domains), such as **Chassis and brakes**. **Not reviewed** shows the cases whose text nobody has read yet.
- **Connections** shows [what belongs together](#knowledge-graph), and **Contradictions** the entries that [do not fit together](#knowledge-conflicts).
- The pencil in an entry changes it, and the bin deletes it. Everybody who can edit the workspace can add, change and delete.
- While you write, **Cancel** goes back without saving. Meadas asks before something that you have typed is lost.

## Knowledge Center {#knowledge-center}

1. Open **Share** in a workspace and click **Knowledge Center**. People in a team can also open it from **Knowledge**.
2. Choose **Organization** for contributions across projects. Search by words or meaning, or select a label. **This workspace** also shows local entries. The totals count entries, cases, confirmed causes and votes for the selected scope and label, before text search.
3. Open a result to read its passages and follow **Related knowledge**. Mark **Useful** or **Did not help**. Each person has one vote per revision and can change it. A vote does not prove a diagnosis. How sure an entry is counts more than votes, see [How sure is it?](#knowledge-evidence).
4. Check the vehicle and software version before applying a solution. The assistant can include up to three organization passages alongside the knowledge of this workspace, and it can read all that is shared of a case.

![Knowledge Center with contributions from across the organization](knowledge-center.png)

**Everything new stays in your workspace.** Other teams only see an entry after somebody who can edit the workspace has shared it:

- **When you write a case, rule or term:** choose **Whole organization** under **Sharing** before you click **Save**. With **Require approval**, an administrator reads it first.
- **Later, and for documents:** open the entry in the **Knowledge Center** under **This workspace**, and choose **Change sharing…**.

Then the title, the tags and the text can be read by all members of the organization, and their assistant can use them. So do not share confidential text or pattern descriptions. Documents and unchecked AI text always need approval. **Workspace only** ends the sharing for all later searches. People may still have copies of earlier answers.

## How sure is it? {#knowledge-evidence}

Below the title of each entry you see how well it is proved. The search shows entries with a better proof before others, however many votes these have:

| Words | What it means |
|---|---|
| **Unchecked AI text** | An AI has written it, and nobody has read it yet |
| **Contributed**, **Reported case** | A person has written it down |
| **Shown by signals** | The case has the steps and signals that prove it |
| **Confirmed cause** | A person has [confirmed the cause](#assistant-confirm) in a recording |
| **Confirmed in 3 recordings** | People have confirmed the same cause in three different recordings |
| **Checked by an expert** | An expert has read it, and says for which vehicles and versions it is right |

**Have you tried the fix of a case?** Then [say what became of it](#knowledge-attempts). This makes the case worth more, or less.

**Are you an expert?** Administrators choose the experts. Then you see **Expert review** in each shared entry that somebody else has written:

1. Write for which vehicles and versions it is right, or what is wrong.
2. Click **Correct** or **Incorrect**. Everybody can read what you have written. **Withdraw** deletes it.

When somebody changes the text of the entry, the results of the fix and the checks of the experts do not count any more, because they were about the old text.

## Results of the fix {#knowledge-attempts}

A cause can be right, and its fix still not enough. So say below each case whether the fix has worked. You can do this for the cases of your team, and for those of other teams.

![A case of another team, with what became of its fix](knowledge-tried.png)

1. Open the case in **Knowledge**, or in the **Knowledge Center** when it is from another team.
2. Go to **Results of the fix**.
3. Write the vehicle, the version and the conditions into the first field, for example “Release 4, below 0 °C”. A fix can work in one version and not in another, so this helps most.
4. Have you done something else than the case says? Write it into the second field. If not, leave it empty.
5. Click one of these:

| Button | Click it when |
|---|---|
| **It worked** | The problem has not come back |
| **It did not work** | The problem was still there |
| **The problem came back** | It seemed to work at first, and then the problem was there again |

- You can say it several times, for example once for each version. **Withdraw** deletes what your workspace has said.
- Other teams see the result and the conditions of a shared case, but never who has written them. When there is a [confidential word](#knowledge-policy) in them, others only see the result.
- The assistant reads this too. It does not propose what has not worked under the same conditions.

**When the problem came back,** the fix does not count any more. The case is under **Came back** in the [overview](#knowledge-overview) of its team. Look at it, then do one of these:

- Correct the case with the pencil: what is the right cause, or the better fix?
- Or say again what became of the fix, for example **It worked** in another version.

## Recurring problems: the same problem in several teams {#knowledge-issues}

Two teams often write a case about the same problem, in other words or in another language. Meadas compares the causes of all cases and puts those together that seem to be the same.

![Recurring problems, with the cases of three teams](knowledge-issues.png)

1. Open the **Knowledge Center** and click **Recurring problems**. The problem that people have confirmed in the most recordings comes first.
2. Click a case to read it.
3. Look at **Same symptoms, but another cause**. Rule these causes out before you change something in the vehicle.

**Only proposed** means that only Meadas has compared the cases. It can be wrong, so read them. Experts and administrators can decide it:

- **All of these are the same problem** confirms it. From then on, the assistant knows it too.
- **Another problem** takes one case out. Meadas does not put it back.

This never changes or deletes a case. You only see cases of your workspace, and those that other teams have shared.

## Experience: what several cases teach together {#knowledge-experience}

One case says what it was once. Three cases about the same problem say more: what they have in common, how to look for it, and which fix helps. The AI can write this down, and an expert checks it.

![An experience that the AI proposes, before an expert has checked it](knowledge-experience.png)

**For experts and administrators**

1. Open **Recurring problems** in the **Knowledge Center**.
2. Choose a problem with at least 3 cases. It must be confirmed: click **All of these are the same problem** first, if that is true.
3. Click **Propose an experience**. The AI reads the cases, and what people have said about [their fixes](#knowledge-attempts). This can take a minute.
4. Compare each point with the cases that are named below it. Correct the text, or take a point out with the cross.
5. Click **Confirm**. Or click **Delete the experience** when it does not help.

**For everybody**

- You see an experience in **Recurring problems** after an expert has checked it.
- The assistant uses it too, when it finds one of the cases. It still has to show the cause in your recording.
- You only see an experience when you can open all of its cases.

**When one of the cases changes,** the experience does not count any more, because it was about the old text. Then only experts and administrators see it. **Propose the experience again** makes a new one. When a case is deleted, its experiences are deleted too.

When there is something [confidential](#knowledge-policy) in the text, Meadas does not save it. Write it in another way.

## Numbers: how well does it work? {#knowledge-numbers}

Click **Numbers** in the **Knowledge Center**. You see how often the assistant has found the right cause, how long it took until a person has confirmed it, and how good the entries are.

![The numbers of the knowledge](knowledge-numbers.png)

- **By domain** shows where knowledge is missing: many problems, and few entries that are proved. Write cases for these first.
- The assistant can only be counted when you say what it was. So [confirm the cause](#assistant-confirm), or rule it out.
- A percentage of three problems says nothing. So below five you only see the numbers, such as 2 of 3.
- The numbers count problems and entries, and never people. Nobody can see here who has asked or confirmed something.
- Administrators can also choose **All teams**.

## Meadas looks for confidential text {#knowledge-check}

Before others can read an entry, Meadas looks through its title, its tags and all its text:

| It finds | What happens |
|---|---|
| An e-mail address, a vehicle identification number, a password, an internal address, or a mark such as “confidential” | The entry waits until an administrator approves it |
| A private key or an access token | The entry stays in its workspace. Take it out of the text to share the entry |
| A word that your administrators have entered | One of both, as they have chosen |

![An entry that waits, with what was found in its text](knowledge-check.png)

To see what was found, open the entry under **This workspace**. After you have changed the text, Meadas looks again. When an administrator has clicked **Reject**, the reason is there too.

::: note
Meadas only knows how such texts look. It does not know that a sentence is a secret of a customer. So read an entry yourself before you share it.
:::

## Rules for the organization {#knowledge-policy}

Under **Workspace context and sharing**, enter labels separated by commas. For example, use `product=Commercial/Truck` and `component=Gateway`. The settings apply to all contributions from this workspace. The choice beside the labels is the most that its entries can be shared. It does not share anything automatically.

Administrators can lock the context and set rules under **Organization policy**. Each rule matches all its labels, including descendants. An empty rule applies to everyone in the organization. The strictest limit wins. In **Awaiting review**, open an entry and read all its passages before clicking **Approve** or **Reject**. Approval permits sharing. It does not certify the technical content. Before **Reject**, you can write a reason for the people of the workspace.

Under **Confidential words**, administrators enter what may not be shared by itself, such as names of customers, code names of projects or signals of a supplier:

1. Open **Organization policy** and click **Add word**.
2. Enter the word. `*` stands for any letters and digits: `PRJ-*` also finds PRJ-4711. Capital letters do not matter, and `Example` is also found in `Example_BrakeStatus`.
3. Choose **Require approval** or **Workspace only**.
4. Click **Save policy**. Entries that are shared already are looked through again. Until this is done, others do not see them.

![Words that limit the sharing](knowledge-words.png)

A rule can also be stricter about what Meadas finds by itself: with the condition `contains=E-mail address` and **Workspace only**, no entry with an e-mail address is shared.

Under **Experts**, administrators enter the user names of people who can [check an entry](#knowledge-evidence) and decide which cases are [the same problem](#knowledge-issues). Put commas between the names, and click **Save experts**. This does not change what was approved.

## Case, rule or skill: which one? {#knowledge-which}

| | Case | Rule | Skill |
|---|---|---|---|
| **It says** | What the cause **was** | What is **normal**, or must be true | How to **find** a cause |
| **You write** | One solved problem: what happened, why, and how you know it | One fact, such as a limit | A method: the steps in their order, and how to decide |
| **Example** | “One front wheel locks before the other: the tire was worn” | “The supply voltage must stay above 11 V” | “Find out who brakes the car: look at the pedal, the ACC and the AEB, and which of them begins first” |
| **The assistant** | Searches for it, and names it as a source | Searches for it, and names it as a source | Works as it says, but never takes it as proof |
| **Used from** | The moment when you save it | The moment when you save it | The click on **Release for everyone**. Before, it is a **Draft** |

**Which one do you write?**

- You have solved a problem, and it can come back: write a [case](#knowledge-case). With a [pattern](#knowledge-pattern), Meadas finds it again in new recordings, also without an AI.
- You know a limit, a normal value, or how signals depend on each other: write a rule.
- You know how to look for the reason, but the cause can be another one each time: write a [skill](#knowledge-skills).

**They work together.** Somebody asks why the car has braked. The skill says what to look at, and in which order. A rule says which values are normal. A case says that the same thing has happened before, and why. The assistant then checks this in the recording, and its answer names the steps that show it.

::: tip
Write a limit that counts for many problems as a rule, not into each skill. Then you only change it in one place.
:::

## Overview: start here {#knowledge-overview}

Are you new in the team, or new to a vehicle? Click **Overview** above the entries. It shows the most important things on one page.

![The overview of the knowledge](knowledge-overview.png)

| Part | What it shows |
|---|---|
| **Start here** | What your colleagues have chosen for you to read first |
| **Came back** | Cases whose fix was not enough: somebody has seen the problem again, see [Results of the fix](#knowledge-attempts) Without such a case, this part is not there |
| **Frequent problems** | Solved cases whose [pattern](#knowledge-pattern) was found in the most recordings. Recordings that are deleted now count too |
| **Lessons learned** | What to do better the next time, from the newest cases |
| **Proposed by the assistant** | Rules and terms from its answers that nobody has decided on. **Keep** saves one, **No** takes it off the list |
| **Not checked yet** | Cases created with one click whose text has not been reviewed. Open one, and click **Confirm text** or **Edit text** |
| **Not confirmed yet** | Answers of the assistant for which nobody has said [what it was](#assistant-confirm). Those whose recording is deleted soonest come first |
| **What is saved** | How full the knowledge is, and how many conversations with the assistant are kept, see [What is saved, and what the assistant learns from](#knowledge-saved) |

Click an entry to read it. The last line says how many answers of the assistant people have checked, and how often it had named the cause.

**To put an entry under Start here:**

1. Open the entry, and click the pencil.
2. Set the check mark **Start here: new colleagues read it first, in the overview**.
3. Click **Save**.

The entries are sorted by their titles. For an order of your own, begin the titles with a number.

::: tip
Choose 5 to 10 entries: the test procedure, the terms of your team, the most important limits, and one or two typical cases.
:::

## A good case {#knowledge-case}

A case helps most when it also says how you know it. Then others can trust it, and do not check the same things again.

![A case with its proof, what it was not, and the lesson](knowledge-case.png)

| Field | What to write |
|---|---|
| **Title** | The problem and its cause in a few words |
| **Symptom** | Observable symptoms, and the affected signals, messages or trouble codes |
| **Cause** | The actual fault and how it led to the symptom |
| **How it was proved** | The measurement or test that shows it, with values |
| **What it was not** | What else you checked, and why it was not the cause |
| **Fix** | What has helped. Later, say below the case [what became of it](#knowledge-attempts) |
| **Lesson learned** | What to check first next time, or how to prevent the problem |

Only the title, the symptom and the cause are needed. You can add the other fields later with the pencil. The fields grow with your text.

The easiest way to a case is one click below an [answer](#assistant-confirm). The AI then writes these fields, and you only read them.

**Proved with** shows the steps of the assistant that belong to the case. Click one to see its result. **Signals** lists the names of their signals. When you have a recording open, **Show them in this recording** adds those that it has too to the graph. A case that you have written without the assistant has no such steps. **Seen in** lists the recordings in which Meadas has found the pattern of this case, also deleted ones.

::: note
The assistant sends fitting cases to the AI. Do not write names of people or customers into them.
:::

## Keep what you have learned {#knowledge-learn}

An answer often shows more than one cause: a limit, a normal value, how signals depend on each other, or what a name means. This helps with other recordings too. So the assistant proposes up to 3 rules and terms at the end of an answer.

![What the assistant proposes for the next time](assistant-learned.png)

1. Look at **For the next time** in the answer.
2. If **Similar in the knowledge** is below a proposal, compare them. Is it there already? Then click **No**. Does it say something else, such as another limit? Find out which one is right, and correct or delete the other one. Click its title to open it.
3. Click **Keep** when a proposal is right and helps others too. It is in the knowledge now, and the assistant uses it from the next question on. **Read it** opens it, for example to correct it.
4. Click **No** when it is wrong, or does not help. **Undo** brings it back.

You have no time for this now? The [overview](#knowledge-overview) of the knowledge collects the proposals of all answers under **Proposed by the assistant**.

**To find more,** let the AI read the whole conversation again:

1. Click **Find rules and terms** below **For the next time**. For an answer in the [archive](#knowledge-archive), the button is at the bottom.
2. Wait until the AI has read the conversation. This can take a minute or two.
3. Read each proposal. Correct it, and choose **Rule** or **Term**. Below it you see its [domain](#knowledge-domains), and which steps of the assistant show it.
4. Tick what is right. **Add a rule** and **Add a term** are for your own.
5. Enter [tags](#knowledge-tags) if this is only true for one vehicle or version.
6. Click **Save 2 entries**. The number says how many you have ticked.

![Rules and terms that the AI proposes](knowledge-learn.png)

::: note
The AI can be wrong here too. What you keep is used in every next question of the workspace, so only take what you are sure of. Nothing is saved when you click **Cancel**.
:::

**When you write a rule or a term yourself,** Meadas also shows what is similar, while you type:

![The new rule has another limit than the one that is there](knowledge-similar.png)

Two rules that say different things are both used by the assistant, so keep only the right one. Meadas compares the words and numbers of the texts. When something says the same in quite other words, it does not find it.

## Skills: how to look for the reason {#knowledge-skills}

A case says what the cause **was**. A skill says how to **find** it: what to look at, in which order, and which result means what. An experienced colleague knows this. When they write it down as a skill, the assistant works like them, for everybody in the workspace.

Meadas comes with 17 skills: 12 for recordings, such as a function that switches off, a trouble code, or an object that the radar or the camera has missed, and 5 for [source code](#assistant-code), such as why the software has decided something, or what a new version has changed. You can add your own.

Click **Skills** above the entries of **Knowledge**. **All skills** at the end of the list of **Skill** in a new question opens the same.

![The skills of a workspace](skills.png)

- Write a word into **Search in the skills** to find one. **Your team** shows only those that your team has written, and **Meadas** only those that come with it. The numbers say how many there are.
- **Comes with Meadas** is the same in every workspace. The others are from your team, with their domain, who has written them, and the date and time of the last change.
- The text below the title says when the assistant uses it. Click a skill to read all of it.
- Under **Steps of the assistant** you see which skills an answer has used, and why. Click the step to read the text, and click the name of the skill to open it.

![A skill of a team](skill.png)

The box above the text says whether the assistant uses the skill: **In use**, **Draft**, **Outdated**, **Switched off** or **Replaced**. The button that changes this is in the same box.

The line above the box says whether the skill helps: how many answers have used it, for how many of these people have said what the cause was, and how often the assistant had named it. Has no answer used a skill of your team? Then write into **When to use it** what people notice, because the assistant chooses a skill only by this and the title.

**Write a skill**

Everybody who can edit the workspace can do this.

1. Click **Skills**, and then **New skill**.
2. Enter a **Title** that says what the problem is, such as “Find out who brakes the car”.
3. Choose **For recordings** or **For source code** under **What it is for**. The assistant only uses a skill for source code when the question has some.
4. Fill in the fields. Only **When to use it** and **How to do it** are needed.
5. Click **Save**. The skill is a **Draft** at first: the assistant only uses it when somebody chooses it for a question.
6. Open a recording whose cause you know. Open the skill there, and click **Try it in this recording**. Write your question, and click **Ask the assistant**. Does it do the right steps, and find the cause? If not, correct the skill with the pencil.
7. Click **Release for everyone**. From now on, the assistant chooses it when it fits. **Back to draft** takes this back.

![The form of a skill](skill-form.png)

| Field | What to write |
|---|---|
| **When to use it** | What people notice or ask, not the cause. The assistant chooses a skill only by this and the title |
| **What it needs** | Signals, messages or files, and what to do when one is missing |
| **How to do it** | One step in each line, in the right order. Click a name next to **Put in a step of the assistant**, such as **Search events**, so that it knows exactly what you mean |
| **How to decide** | Which result means which cause, with your limits. Also what rules a cause out |
| **What to watch out for** | What looks like a fault but is none |

::: tip
Keep it short. The AI reads all of it again with each step, so 1,000 to 2,000 letters work better than a long text. 6,000 are the limit, and the bar next to **Save** shows how many you have. Names of your signals and your limits help most.
:::

**Learn from incorrect answers**

When the assistant was wrong and you know the real cause, the AI can write a skill from it, so that the assistant looks at the right place the next time. Everybody who can edit the workspace can do this, if your server has an AI.

1. Below the wrong answer, click **This was not it** at each wrong cause and say why. Then write what it really was into **Other cause**.
2. In **Knowledge**, click **Skills**, and then **Learn from incorrect answers**. The list has all answers that did not name the cause, or named a wrong one too, and whose real cause is known.
3. Choose 1 to 5 answers about the same kind of problem. With several answers, the skill fits better to new problems than with one.
4. Click **Propose a skill**. This can take a minute or two.
5. The form of a skill opens, with the texts of the AI. **What went wrong** at the top says what the assistant did wrong. Read all of it, and correct it. Is a cause of today written there as if it was always the cause? Then change it: a skill says how to look, and not what comes out.
6. Click **Save**. It is a draft, as every new skill. Try it in the recording of the wrong answer and in another one, and then click **Release for everyone**.

![Answers that were wrong, with the real cause](skills-wrong.png)

Nothing is saved before you click **Save**. When the AI thinks that a skill that comes with Meadas should be better, the form is an own version of it. When it is a skill of your team, the form says so: mark the old one as outdated when you use the new one. The list shows which skill was made from an answer.

**Write a skill as a file**

You can also write a skill in an editor, without Meadas. This helps colleagues who do not work with it, or when you want to keep your skills with your source code.

1. Click **Skills**, and then **Download template**. You get a Markdown file (.md) with all parts of a skill, what to write into each, and the names of all steps of the assistant.
2. Open it in any text editor, and replace the texts. Keep the headings. The lines at the top that begin with `#` are only for you: Meadas leaves them out.
3. Click **Skills**, then **Import files**, and choose the file. You can choose several at once.
4. Each one is a **Draft**. Read it, try it as above, and click **Release for everyone**.

Files with the name `SKILL.md` from other AI tools work too. Only their text is taken, not the scripts that some of them have.

**Change a skill that comes with Meadas**

You cannot change it, but you can have your own version, for example with the names of your signals.

1. Open the skill, and click **Create your own version**.
2. Change the texts, and click **Save**. It is a draft, so nothing is different yet.
3. Try it, and click **Release for everyone**. The assistant now uses your version, and the other one is **Replaced**. When you delete your version, or set it **Back to draft**, the other one is used again.

A skill does not fit to your work at all? Open it and click **Switch off**. This is for the whole workspace. **Switch on** takes it back.

**Take a skill to another workspace**

1. Open the skill, and click **Save as file**. You get a Markdown file (.md).
2. In the other workspace, click **Skills**, then **Import files**, and choose one or more files.
3. Each one is a draft there. Read it before you click **Release for everyone**.

**Good to know**

- **Tags:** when you choose [tags](#knowledge-tags) under **Knowledge for**, the assistant only uses the skills of your team that have all of them, and those without a tag.
- **Outdated:** the assistant does not use the skill any more, and nobody can choose it. You still find it.
- A skill only says how to look. It is no proof: each cause must still name the steps that show it in your recording. And a skill cannot do more than [the steps of the assistant](#assistant-steps). It changes nothing.

::: note
The assistant follows a skill in every question that it fits to. So a wrong limit in a skill gives wrong answers to everybody. Let a colleague read it before you click **Release for everyone**, and test it with [standard questions](#knowledge-standard).
:::

## What is saved, and what the assistant learns from {#knowledge-saved}

| What | How long | Does the assistant use it for other questions? |
|---|---|---|
| Documents, cases, rules and terms | Until somebody deletes them | Yes, except what is **Outdated** |
| [Skills](#knowledge-skills) | Until somebody deletes them | Yes, as the way to work. Not what is a **Draft**, **Switched off** or **Outdated** |
| The steps and signals that prove a case | As long as the case, also when the recording is deleted | Yes. For a similar problem, it does the same steps |
| Your questions, all steps with their results, and the answers | As long as the recording, then in the [archive](#knowledge-archive) | No, only when you [ask more](#assistant-talk) in the same conversation |
| The curves | As long as the recording | No |

The assistant does not learn from its conversations by itself. Nobody has checked them, and it would repeat its own mistakes. People see their causes and signals under [Connections](#knowledge-graph), marked as **Only proposed**. It learns when you [confirm a cause](#assistant-confirm), or [keep a rule or a term](#knowledge-learn). Both take one click.

A workspace has room for 5,000 entries. **What is saved** in the [overview](#knowledge-overview) shows how many you have.

## Recognize a solved problem in a new recording {#knowledge-pattern}

You have found out why something happened. Save the cause together with its **pattern**: the signals and values that belong to it. Then Meadas searches every new recording of the workspace for this pattern. When it is there, everybody who opens the recording sees your cause and fix. This needs no AI.

![A new recording has the pattern of a solved case](known-problem.png)

**Save the case with its pattern**

1. Open the recording with the problem, and click **Events**.
2. Search for the signs of the problem, for example battery voltage below 7 V **and** radar state = 0, for at least 0.5 s. Check that the results are the right places, and no others.
3. Click **Save as case**.
4. Enter the **Title** and the other fields, see [A good case](#knowledge-case). The search is chosen under **Pattern in the recording**.
5. Click **Save**.

![A case with the search that finds it again](case-pattern.png)

If the [assistant](#assistant-answer) has found the cause, click **This was it** instead. When a search for events is the evidence of this cause, it becomes the pattern of the case. Open the case to check it.

**When the pattern is in another recording**

- The list of files says **1 known problem**. When you open the recording, the case is above the graph.
- **Show** finds the places in **Events**. **Read case** opens the whole case. **Ask the assistant** writes a question for you: does the same cause fit here?
- **Match** says in one line whether the case is about the same vehicle, control unit, version, signals and trouble codes, see [below](#knowledge-fit).
- The cross hides the known problems of this recording, and **Show a known problem** brings them back.

::: note
The same pattern can have another cause. The case is a suggestion, so check it before you change something on a vehicle.
:::

**A good pattern**

- Use 2 to 4 conditions that are only true when the problem is there. With only one condition, such as speed below 10 km/h, nearly every recording has it.
- Leave a little room: when the voltage fell to 6.8 V, search for below 7 V.
- Signals are found by their names. A recording without these names cannot be searched, and Meadas does not compare the shape of curves.

To change the pattern of a case, open a recording, search in **Events** for the new one, open the case under **Knowledge** in **AI Assistant**, and click the pencil. Recordings that are already there are searched when you click **Check all recordings again** in [Checks](#checks). A workspace can have 200 cases with a pattern. A case that is **Outdated** is not suggested.

## How well does a case fit to my recording? {#knowledge-fit}

Two problems can look the same, and still have another cause: in another vehicle, or with another version of the software. So Meadas compares the case with the recording that you have open. This needs no AI.

![A case, compared with the open recording](knowledge-fit.png)

1. Open a recording, and open a case there: with **Read case** above the graph, or under **Knowledge** in **AI Assistant**.
2. Look at **How well it fits to this recording**. Each line has its reason.

| Line | What Meadas compares |
|---|---|
| **Vehicle** | The VIN that a tester has read in both recordings. Without it, the folders of both recordings and their tags |
| **Control unit** | Which control unit has sent the signals. Not every file says this |
| **Version** | The version numbers that a tester has read in both recordings, or the version of the source code |
| **Signals** | Whether the signals that have proved the case are in this recording too |
| **Trouble codes** | Whether the codes in the text of the case were read in this recording. Open **Diagnostics** once before, so that Meadas knows them |

- **the same** and **partly the same** speak for the case.
- **different** does not mean that the case is wrong. But check first whether the difference matters, for example with the team of the case.
- **not known** does not speak for the case, and not against it. Nobody knows it yet.

The assistant gets the same lines when it reads a case. This comparison is no proof: only the values in your recording show the cause.

## Write entries without Meadas {#knowledge-template}

Some colleagues do not work with Meadas, or have no connection to it. They can write in Word what they know.

1. Click **Download template** in **Knowledge**. You get a Word file with an example, tables for cases, rules and terms, and what to write into each field.
2. Give it to your colleagues. They fill in one table for each solved problem, and one row for each limit or word.
3. When it is back, click **New case**, **New rule** or **New term**, and copy the texts into the fields with the same names.
4. For a case with a **Pattern in the recording**, search for the pattern in **Events** first, then click **Save as case**. See [Recognize a solved problem in a new recording](#knowledge-pattern).

::: note
You can also add the filled in file with **Add documents**. Then the search and the assistant find its text, but it is a document: it has no pattern, so Meadas does not suggest it by itself. Delete the examples first.
:::

For [skills](#knowledge-skills), there is another template: click **Skills**, and then **Download template**. Meadas can import it, so nobody has to copy the texts.

## Add requirements {#knowledge-requirements}

Add the requirements of your project as a table. Then everybody finds each one by its ID, Meadas searches them for every question to the assistant, and the assistant can [check a recording](#assistant-requirements) with them.

1. In the tool where your requirements are, such as DOORS, Polarion, Codebeamer or Jira, export them as Excel (.xlsx) or CSV.
2. Look into the file: the first row needs the names of the columns, see below.
3. Open **Knowledge**, and click **Add documents**. Choose the file.
4. Enter **Tags** for the vehicle and the version, such as `Model A, Release 4`.
5. Click **Add the document**.

| ID | Title | Description | Status |
|---|---|---|---|
| BRK-12 | Brake light | The brake light shall be on 0.3 s after the driver has pressed the brake pedal at the latest. | Approved |
| BRK-14 | No locked front wheel | While the vehicle drives faster than 15 km/h, no front wheel shall turn slower than 10 km/h. | Approved |

- **The ID:** its column can be named for example `ID`, `Req ID`, `Requirement ID`, `Object Identifier`, `Key` or `Number`, also in German, Chinese or Japanese.
- **The text:** `Description`, `Text`, `Requirement` or `Object Text`. A `Title`, `Name` or `Summary` is added to it.
- **All other columns** are kept as lines below the text, such as `Status: Approved`. Columns with people and dates, such as `Author` or `Created on`, are left out.
- **The status:** the assistant leaves out requirements that do not count any more, see [Status of requirements](#requirement-status).
- A row with a text and no ID is a chapter for the rows below it.
- An Excel file can have several sheets. Sheets without such columns are left out.
- An old Excel file (.xls) cannot be read. Save it as .xlsx first.

![The requirements of a file, and what is different from the version before](knowledge-requirements.png)

**To find one,** type its ID into the search, such as `BRK-14`. It is always the first result. You can also type words, also in Chinese or Japanese: `制动灯` finds the sentences with this word.

**When there is a new version,** export the file again with the same name, and add it with the same tags. Meadas marks the older one as **Outdated** by itself, so the assistant only uses the new one. The new entry says how many requirements are new, changed and removed. If the file has another name now, mark the older one yourself, see [Tags and old versions](#knowledge-tags).

::: note
For every question, the requirements that fit are sent to the AI, with their texts. Ask first if your customer allows this.
:::

## Status of requirements {#requirement-status}

Some requirements of a project are rejected or not finished. The assistant should not check a recording with them. Meadas looks for the column with the status by itself, for example `Status`, `State`, `状态` or `ステータス`, and knows many usual words:

| Status in your file | What the assistant does |
|---|---|
| `Rejected`, `Obsolete`, `Deleted`, `Cancelled`, `废弃`, `廃止` | It leaves the requirement out. Only when you ask with its ID, it reads it, and knows that it does not count any more |
| `Draft`, `In review`, `New`, `Proposed`, `评审中`, `未承認` | It uses the requirement, but approved ones come first |
| `Approved`, `Agreed`, `Released`, `Implemented`, or no status | It uses the requirement |

You still find all of them with the search. They are marked with **Rejected** or **Draft**.

**Is there no status in your file,** for example because you have only exported the agreed requirements? Then you have nothing to do: all of them count as agreed.

**Your project has other names?** When a column looks like a status, the file has the mark **Status unclear** in the list. Until you have said what the status means, the assistant uses these requirements. You need the right to edit the workspace:

1. Click the file in **Knowledge**.
2. Click **Choose the column** or **Define the meaning** in the yellow box.
3. Choose the **Column with the status**. If there is none, choose **None: use all requirements**.
4. For each value, choose **Use it**, **Draft: approved ones come first** or **Leave it out**. Look at those with the mark **Unknown** first.
5. Click **Save**.

![Meadas does not know three of the values yet. One of them was just chosen](requirement-status.png)

You only do this once. Meadas remembers it for the workspace, and uses it for all files with the same columns, also for those that are there already and for new versions. If a new value comes, the file has the mark again.

- Meadas may propose a column, but it does not use it before you click **Save**. With a wrong one, it would leave out requirements that count.
- If the column is something else, such as the status of a test, click **It has no status** in the yellow box.
- **To change it later,** open the file and click **Change** or **Choose a column** at the end of the gray text. Do this too if your status has a name that Meadas does not notice.
- A column can only be chosen if it has 50 different values or fewer. Columns with people and dates are not in the list.

## Add many tickets of Jira {#knowledge-tickets}

Your team has probably solved many problems before it has used Meadas. They are in Jira. Add them all at once. Then the search and the assistant find the ticket of an old problem that looks like the new one, with its cause and its solution.

You need no token for this, and your administrator does not have to connect Jira.

1. In Jira, search for the tickets, for example for all bugs of a project that are closed.
2. Click **Export**, and choose CSV with all fields. You can also save the table as Excel (.xlsx).
3. Open **Knowledge**, and click **Add documents**. Choose the file, or several files. Jira in the cloud exports up to 10,000 tickets at once, and a Jira on an own server often only 1,000.
4. Enter **Tags** for the vehicle, such as `Model A`.
5. Click **Add the document**.

![The tickets of an export, with what people have written about the cause](knowledge-tickets.png)

- **What is read:** the title, the description, the solution, fields of your project such as `Root Cause`, and the comments. Of very long comments, the newest ones stay.
- **Names of people** are taken out, in the columns for them and in the texts of the ticket. E-mail addresses too. Other names, for example of customers, stay. Look into the file first.
- **To find a ticket,** type its key into the search, such as `VEH-101`, or say in your own words what is wrong.
- **What the assistant does with it:** it reads the tickets that fit your question, and checks with your recording whether it is the same problem. It knows which tickets were never solved.
- **Export again** when there are new tickets. If you use the same name and tags and the file has the older tickets too, Meadas marks the older file as **Outdated** by itself. A file with only the newest tickets is added to the others.
- **Links** in the texts of a ticket stay, for example to an analysis, or to the change on GitHub or Bitbucket. Meadas can [read the change](#knowledge-ticket-changes) for you. What Jira shows under **Web links** and **Development** is not in its export. Write such a link into a comment if it is important.
- **A ticket is no case.** It has no pattern, so Meadas does not look for it in new recordings. [Find cases in the tickets](#knowledge-ticket-cases), or write a [case](#knowledge-case).
- Tickets of the type `Requirement` stay [requirements](#knowledge-requirements).

::: note
Everybody in the workspace can read the tickets, also people who cannot open them in Jira. The tickets that fit a question are sent to the AI. Ask first if this is allowed.
:::

## Find cases in tickets {#knowledge-ticket-cases}

Thousands of tickets are too many to read. Most of them teach nothing: they are open, they are there twice, or nobody has written what the cause was. The AI can make a short list of solved cases from them, and you choose the good ones.

You need to be in a [team](#teams), and able to edit the workspace.

1. Open **Knowledge**, and click the entry with your tickets.
2. Click **Find cases in tickets**. The first lines say how many problems there are, and which tickets were left out.
3. Choose how many problems the AI reads now, and click **Find cases**. The most frequent problems come first. Keep the page open. You can close the window of the knowledge meanwhile.
4. Read each case. Below **Cause** and **Fix** are the words of the ticket that say it. Compare them.
5. Click **Keep** when the case is right and helps others. It is in the knowledge now, and the assistant uses it. **Read it** opens it, for example to correct it or to add a pattern.
6. Click **No** when it is wrong, or does not help. **Undo** brings it back, under **Decided**.

![Cases that the AI has found in the tickets of an export](ticket-cases.png)

- **Change in the source code** has the links of the tickets to GitHub or Bitbucket. Click one to see how the problem was solved. You need access there. **Links in the tickets** has the others, such as an analysis.
- **No ticket has …** means that the AI has written the name of a signal or a trouble code that is not in the tickets. Check the text first.
- **Similar in the knowledge** shows cases with the same symptom. Is it the same problem? Then click **No**.
- **No clear cause** lists problems whose tickets do not say the cause. They are still found by the search. When such a ticket has a link to a change, [the AI can read it](#knowledge-ticket-changes).
- **Which tickets belong together** is decided by the words that they have in common. So one problem can be there twice, and you see that by **Similar in the knowledge**.
- **After the next export,** only new problems are read. What you have decided stays.
- The assistant knows that such a case is from old tickets, and that no recording has proved it.

## Read the change in the source code for a case {#knowledge-ticket-changes}

Often a ticket only says “fixed”, with a link to the change on GitHub or Bitbucket. The AI can read this change too. Then the case also says what was changed, and sometimes the cause, because somebody has written it into the commit.

You need a [token](#my-tokens) that can read the repository, if it is private. You only see the check mark and the button when an administrator allows that the AI reads source code.

1. Open **Find cases in tickets**.
2. Leave the check mark at **Also read the changes in the source code**. Without it, the AI only reads the tickets.
3. Click **Find cases**. Each problem takes some seconds longer.

Has the AI read a problem before? Then click **Read the change** below the case, or below the problem in **No clear cause**.

![A case with the change in the source code](ticket-changes.png)

- Under **Fix**, the text after **In the source code** says what was changed.
- Words from the message of a commit have the name of the change in front of them, such as `front-radar #212`.
- **Not read** says why a change is missing. Often your token cannot read this repository, or has expired.

::: note
Everybody in the workspace can read the case, also people who cannot open the repository. The texts of the case have no lines of the code, but they can have names of functions and values. The change is sent to the AI of your server. Read the case before you click **Keep**.
:::

## The code of the fix {#knowledge-fix}

When you **Keep** a case for which the AI has [read the change in the source code](#knowledge-ticket-changes), the code that was changed stays with the case. This is only the change that the AI has read, not the whole source code.

- **You find the case better.** You can search for a name that is only in the code, or say what the code does. The assistant finds the case in the same way.
- **The assistant reads the code** when it opens the case. So it can compare the old problem with yours.

To see it, open the case in **Knowledge** and click **Code of the fix**. Red lines were removed, and green lines are new.

![A case with the code that has solved the problem](ticket-fix.png)

Only people who can edit the workspace see the code. Others also find the case with it, but they do not get the code. When you delete the case, its code is deleted too.

## Add many documents {#knowledge-many}

You can add a thousand documents at once.

1. Click **Add a folder** and choose the folder.
2. Enter **Tags** that all of these documents get, such as the project. You can also leave this empty.
3. If there are folders inside, their names can become tags too, for example `Model A` and `Release 4`. Remove the check mark if you do not want this.
4. Leave **Domain** on **Automatic**, or choose one for all of them, see [Domains](#knowledge-domains).
5. Click **Add the documents**.

![A folder was chosen: its inner folders become tags](knowledge-add.png)

Keep the page open while it is sending. You can close this window and go on working. Then the server reads the documents by itself, and you can close the page too.

- Did the connection break, or did you click **Stop**? Choose the same folder again. Documents that are there already are skipped.
- **Not readable** shows the documents that had a problem, each with its reason. Meadas keeps only the text of a document. Pictures are not read, so a scanned PDF needs text recognition (OCR) first. Then add it again.

## Tags and old versions {#knowledge-tags}

A limit of one vehicle or version can be wrong for another one. Tags keep them apart.

- Give an entry tags for its project, vehicle and version, with commas between them: `Model A, Release 4`. Without a tag, it is for everything.
- Click tags above the list to see only the entries that have all of them. This works for the search too.
- To change many entries, set the check marks on the left, or **Select all**. Then type a tag and click **Add tag**, or click a tag under **Remove a tag**.
- **Mark as outdated** is for old versions. You still find them, but the [assistant](#assistant) does not use them any more. **Not outdated** takes this back.

## Domains: the part of the vehicle {#knowledge-domains}

Several teams can use one workspace: one works on the brakes, another one on the battery. So each entry has a domain, such as **Chassis and brakes**. You do not have to choose it. The AI does it:

- when it writes a case after **This was it**, or proposes a rule or a term
- a moment after you have saved an entry with the domain **Automatic**
- when the server has read your documents

When it is not clear, the domain is **General**: for all parts of the vehicle.

**To correct a domain,** open the entry and choose another one next to **Domain**. It is saved at once.

- Click a domain above the list to see only its entries. This works for the search too.
- To change many entries, set the check marks on the left, then choose **Set the domain**.
- The [assistant](#assistant) first looks into the domain in which the problem is noticed. It still finds the entries of the others, because the cause is often somewhere else: a weak battery can make a radar report a fault.

**When entries have no domain yet,** for example documents that you have added while you use [your personal token](#ai-token), Meadas says so above the list:

1. Click **Sort with AI**. The AI proposes a domain for each of them.
2. Look at the list, and choose another domain where it is wrong.
3. Click **Save 7 domains**. The number says how many entries there are. Nothing is saved before that.

![The AI proposes a domain for each entry](knowledge-sort.png)

**To change the list of domains,** for example because your team works on heat pumps:

1. Click **Domains** above the list.
2. Write another name into a field, or click **Add a domain** or the bin.
3. Click **Save**.

![The domains of a workspace](knowledge-domains.png)

Each workspace has its own list. With a new name, a domain keeps its entries. The entries of a domain that you remove have none then, and you can sort them again. The number on the right opens the entries of a domain.

::: note
A domain is only for the order. What is true for one vehicle or version only needs a [tag](#knowledge-tags). To choose the domain, the AI gets the title, the tags and the beginning of the text of an entry, and the names of the signals of a case. Without an AI, you choose the domain yourself.
:::

## Connections: what belongs together {#knowledge-graph}

Which causes had this trouble code before? Which signals show a worn tire? **Connections** answers this for all entries and all answers of the assistant in the workspace. This needs no AI.

![The connections of a cause](knowledge-graph.png)

1. Click **Connections** above the entries.
2. Search for a cause, a signal or a trouble code, or choose a kind such as **Causes** or **Signals**. Then click a line of the list.
3. The picture shows what you have chosen in the middle. On the left is what you see: symptoms, signals, trouble codes, requirements, tickets, and the methods that have shown the cause. On the right is what it means: causes, fixes, versions of the software, domains and tags. Each box says how it belongs to the middle, such as **is solved by** or **is seen in**. A thicker line was seen more often, and in fewer other places.
4. Click another box to put it in the middle. **Select another topic** goes back to the list.
5. **Source** lists the entries and answers behind the picture. Click one to open it. **Contradicted** means that another entry says something else, and nobody has [settled it](#knowledge-conflicts).

The lines and marks say how sure it is:

| Mark | What it means |
|---|---|
| **Confirmed** | Confirmed by a person |
| **Written down** | Documented in the knowledge |
| **Only proposed** | Stated only by the assistant, not confirmed. Check it before you rely on it |
| **Ruled out** | Ruled out by a person |

You do not have to do anything for it. Meadas reads each new entry and each finished answer by itself within a few minutes, also those whose recording was deleted. Questions that go on with a conversation count once. Below an entry, **Connected with** shows others about the same things.

::: note
The assistant never gets what is **Only proposed**. It could take its own mistakes for facts. [Confirm the cause](#assistant-confirm) when you know it, then it helps with the next question.
:::

## Contradictions: entries that do not fit together {#knowledge-conflicts}

One rule says 11.5 V and another one says 9 V. Which one is right? Meadas compares each new or changed case, rule and term with similar entries, also with documents. **Contradictions** above the entries shows what does not fit, and how many of them nobody has decided.

![Two rules with different limits](knowledge-conflicts.png)

| Mark | What it means |
|---|---|
| **Contradiction** | Both cannot be true for the same vehicle |
| **Condition missing** | Both can be true, but only under different conditions, and the texts do not say them |
| **Possible** | Meadas has only compared the limits and words, without an AI. Read both |

For each of them, do one of these:

- Click the title of the wrong entry, and correct it with the pencil. Meadas then compares it again.
- Click **This one is outdated**. People still find the entry, but the assistant does not use it any more.
- Are both right? Click **Both are correct…**, write why, and click **Save**. The assistant reads this too, so write the condition, for example “9 V is only for the start of the engine”.

Until somebody decides, the assistant knows that the two entries do not fit, and does not take one of them for a fact. Entries with different [tags](#knowledge-tags) are for different vehicles or versions, so they do not contradict each other.

**Compare all again** compares all cases, rules and terms once more, for example after you have added many documents. Documents are not compared with each other.

::: note
With an AI, the texts of the new entry and of up to 12 similar ones are sent to it by itself. The tokens count for the person who has added the entry, or for you if you click **Compare all again**. The AI must quote the words of both entries, and Meadas checks that they are really there. Still, it can be wrong or miss something.
:::

## Open questions {#knowledge-questions}

This list shows what is missing in your knowledge. You only see **Open questions** above the entries if there is one.

![Questions that the knowledge could not answer](open-questions.png)

A question to the assistant gets on this list by itself when:

- the assistant has searched the knowledge, but nothing there has helped, or
- people have [ruled out](#assistant-wrong) all causes.

1. Click **Open questions**.
2. Find out what the answer is, for example from a colleague. Click the name of the recording to open it.
3. Write a few words into **Cause known?**, and click **Save**. This makes a case, and the question leaves the list.
4. Or click **Create case** to fill in all fields yourself, or **Create rule** for a limit.

**Close question** takes a question off the list without an entry, for example when it was only a test. The answer stays in the recording.

::: tip
Look at this list once a week with your team. It says what to write down next.
:::

## Archive: answers of deleted recordings {#knowledge-archive}

Recordings are large, so they are [deleted](#expiry) after some time. What the assistant has found in them is small, and stays. There is no limit of time, unless your administrator has set one.

![The archive with two answers](knowledge-archive.png)

1. Click **Archive** in **Knowledge**. You only see it if something is in there.
2. Type words into the search: from the question, a cause, a signal, a file name or a person. Or click **Confirmed** or **Not confirmed** to see only these.
3. Click an answer to read it.

![An answer whose recording was deleted](archived-answer.png)

You see the question, the causes with what people have said about them, all steps with their results, and the names of the signals. The recording itself, its curves and its frames are gone. If somebody uploads the same file again, there is a link to it.

- Did you find out later what it was? Click **This was it**, or write a few words into **Other cause**, see [Confirm the cause](#assistant-confirm).
- **For the next time** and **Find rules and terms** propose what is also useful for other recordings, see [Keep what you have learned](#knowledge-learn).
- **No case needed** is for an answer that is not about a problem.
- **Mark as outdated** puts an answer at the end of the list.
- **Report** shows the answer on one page, to print or save. The bin deletes the answer for good: the person who asked can do this, and everybody who can edit the workspace.

::: note
The assistant never uses the archive, because an answer that nobody has checked can be wrong. It only learns from the cases, rules and terms that people save, see [What is saved](#knowledge-saved).
:::

An answer comes into the archive when its recording is deleted for good. When you delete a recording yourself, that is after its days in **Recently deleted**. Questions without an answer, and those that somebody has deleted, are not kept. The archive is deleted together with its workspace.

## Test the assistant with standard questions {#knowledge-standard}

Is the assistant better after you have added documents or a skill, or with another AI model? Do not guess: test it with problems whose cause you know.

![The standard questions of a workspace, and the tests with them](standard-questions.png)

**Collect the questions**

1. Click **Standard questions** above the entries, and then **New standard question**. For a case that has a recording, open the case and click **Use as standard question**: most of the form is filled in then.
2. Choose the **Recording**. It must be in this workspace.
3. Write the **Question** as somebody would ask who does not know the answer yet.
4. Write the **Confirmed answer**: the cause that you have proved.
5. Enter **Tags** if only the knowledge of one vehicle or version counts. Click **Save**.

Begin with 5 solved problems. 20 to 30 different ones say much more. A workspace can have 100.

**Test**

1. Click **Test the assistant**.
2. Write what is new since the last test. You can also leave this empty.
3. Click **Start test**. Keep the page open until the test is finished. You can close this window and go on working.

A test asks the AI many times, which costs tokens. The number is there before you start. **Stop** interrupts the test, and **Continue** goes on, also on another day. Only the person who has started a test can continue it.

![The result of a test. One question is answered better than in the test before](standard-test.png)

| Verdict | What it means |
|---|---|
| **Correct** | The first cause of the assistant, or its summary, is the confirmed answer |
| **Among the causes** | Another cause in its list is the confirmed answer |
| **Not found** | The assistant did not name it |
| **Skipped** | There was a problem, and you clicked **Skip this question**. It does not count |

- The AI compares the answers, and it can be wrong. Click **Answer of the assistant** to read the answer, and correct the **Verdict** there.
- When you see “better than before” or “worse than before”, it is compared with the last test that had this question.
- Do not change much at once. Test, add documents of one kind, and test again. Then you know what has helped.

::: note
The answers of an AI differ a little each time, so one or two questions more or less can be chance. And in a test the assistant does not get what would tell the answer: cases from the same recording, its bookmarks, and causes that were ruled out.
:::

::: tip
Write rules with the names of the signals as in the recording. Then the assistant knows what to check.
:::

# Feedback {#feedback}

Something is wrong, you miss something, or you do not know how to go on? Tell the administrators, without leaving the page where you are.

## Report or ask {#feedback-send}

1. Click **Feedback** at the top of the page. In a recording, it is the speech bubble at the top right, or `F2`.
2. Choose what it is about, see the table below.
3. Enter a short **Title**, and answer the question below it.
4. A picture often says more than words. Click **Add picture**, paste a screenshot with `Ctrl+V`, or drop a file on the page.
5. Click **Send**.

| Choose | When |
|---|---|
| **Bug** | Something does not work as expected |
| **New feature** | Meadas cannot do something that you need |
| **Improvement** | Meadas can do it, but could do it better |
| **Support** | You have a question, or need help |

![The form for a bug, a wish or a question](feedback.png)

- You can add 5 pictures at once: PNG, JPEG or WebP, with up to 5 MB each. Check first that they show nothing private. The small cross removes a picture again.
- **Also send the page, version and browser** helps to find a bug. Point at it to see what is sent. From the address, administrators can open the same recording. Take the tick away if you do not want to send it.
- You can close the form to look something up. What you have written is still there when you open it again, until you load the page again or sign out.
- When a page could not be shown at all, click **Report this problem** there. The technical details are already in the form.

## Your requests {#feedback-requests}

**Feedback**, **Your requests** lists all that you have sent, and its state: **New**, **Planned**, **In progress**, **Done** or **Declined**. Each kind and each state has its own color. Click a title to read the answers, and to write a comment, also with pictures. Click a picture to see it in full size.

Each request has a number, such as **#12**. Name it when you talk to an administrator, or send the address of the open request. A number is never used again.

![What you have sent, and how far it is](feedback-requests.png)

- A number on the button **Feedback** says that something is new: an answer, or another state. In the list, these requests have the word **Updated**. You also find it behind the [bell](#notifications).
- Only you and the administrators can see your requests, the comments and the pictures.
- You can delete a request as long as it is **New** and nobody has answered.

# Administration {#administration}

Administrators have **Administration** at the top of the list of files. A number on it says how many people want to create a team. The page shows the disk, recordings, workspaces, teams and people for the last 7 to 365 days, and what needs a look. Choose the days under **Time**. **Costs** and **Prices** next to the title open the pages for [what the teams pay](#admin-costs).

![The report for administrators](report.png)

- **Needs attention:** a disk, a team or a person near the limit, teams whose managers have not signed in for 90 days, and workspaces that nobody uses.
- **People at the same time:** how many people used Meadas in the same 10 minutes. Each column is the highest number of one day. Point at it to see when this was. Only the number is kept, not who the people were.
- **Upload and reading times:** how long files take, see [below](#file-times).
- **AI usage:** questions and tokens per day, person and use, and how many suggestions people kept. It never says what was asked.
- **Teams:** their cost centers, managers and storage, see [below](#give-roles).
- **Workspaces:** open, rename, share or delete each one, or give it to another team. **Team or person** says whose it is. Click the number under **Databases** to open its DBC and ARXML files.
- **People:** the team of everybody, who is an administrator, and how much is in **My workspace** of each person.
- **Print or save as PDF**, or save the lists as CSV. Of a long list, only the rows on the page are printed. The CSV file has all of them.

![Teams, workspaces and people](report-lists.png)

## See if the server works {#server-state}

**State of the server**, at the top of **Administration**, says if all parts of Meadas work.

![Two parts of the server need a look](server-state.png)

1. Read the sentence next to **State of the server**. Parts that need a look are below it, with what is known and what to do.
2. Click **Show all parts** to see the others too, and the jobs that have failed in the last 7 days.
3. Give the text under **Details** to the person who runs the server. It often names the command that says more.

| State | What it means |
|---|---|
| **Works** | All is well |
| **Needs attention** | It still works, but not for long. For example, the disk is nearly full, or there is too much to do |
| **Does not work** | Somebody has to do something. All administrators are told |
| **Not set up** | This server does not use it. Without a **Backup**, all recordings are lost when the disk breaks |

When a part does not work for a few minutes, all administrators get a notification behind the [bell](#notifications), and an e-mail if the server sends some. They get another one each day until it works again. To get no e-mails about it, click your name, and untick **Problems of the server**.

::: note
A job that has failed is mostly no problem of the server: the file is damaged, or it is in a format that Meadas cannot read.
:::

Sometimes a message says **An error occurred on the server** and has a number. Send this number to the person who runs the server. It is also in the log, next to the reason.

## Open the workspaces and databases of others {#others-workspaces}

As an administrator, you can open everything in all workspaces. But your own lists only show the workspaces of your team, your own one, and those that others share with you. This is why **Databases** can be empty although your colleagues have many files there: each workspace has its own library.

![An administrator chooses the databases of somebody else](others-workspaces.png)

1. Click the name of the workspace above the list of files. Or, under **Databases**, click **Library of “…”**.
2. Type a part of the name of the workspace, or the name of its team or person. This searches your workspaces and those of everybody.
3. Click the workspace under **Workspaces of others**. Now you see its recordings or its databases.

Without a search, **Workspaces of others** lists those that were used last, and leaves out the empty ones.

At the top, **You are viewing this workspace as an administrator** reminds you that it belongs to somebody else. You can change and delete everything in it, so be careful. **My recordings** or **My databases** goes back to your own workspace.

::: note
Do you need a workspace often? Ask a manager of its team to share it with you. Then it is always in your list under **Shared with me**.
:::

## How long files take {#file-times}

**Upload and reading times**, in the middle of **Administration**, shows how fast files arrive and how soon people can work with them.

![How long the upload and the reading take](report-times.png)

1. Choose the days at the top of the page, next to **Time**.
2. Point at a day in **Upload speed per day** or **Reading speed of bus logs per day** to read its value.
3. Compare the formats in the table.
4. Click **Slowest** to see the files that took longest, or **Latest** for the last ones.

| Column | What it is |
|---|---|
| **Upload** | From the start of the upload until the last part of the file has arrived. Breaks of more than 10 minutes do not count |
| **Waiting** | Until the server had time for the file. Long times mean that it has too much to do |
| **Reading** | Until people can open the recording |
| **Preparing signals** | When somebody looks at signals for the first time, they are converted. This is the time for one group of signals in the table of formats, and for all of them in the list of files |

::: note
MF4 files have no **Reading speed**. At first, only the list of their signals is read, and their frames if they have some. The rest is read under **Preparing signals**.
:::

The times are measured from the day when the server got this feature, and stay when a recording is deleted. Then its name is gone. Videos and the examples are not counted.

## Approve new teams {#give-roles}

Requests to [create a team](#create-team) are listed at the top of **Administration**, under **Requests for new teams**.

1. Check the name, the cost center and the description.
2. Click **Approve**. The requester becomes the manager of the team. Or click **Decline**. You can enter a reason, which is visible to the requester.

![Two requests for new teams](new-teams.png)

The list **Teams** below shows all teams with their cost centers and managers.

- **Open** shows the page of the team. Administrators have the same permissions there as its managers. For example, they can assign another manager when all managers are absent.
- **Storage** changes the storage limit of the team. If the limit is below the current usage, nothing is deleted, but new uploads are blocked.
- **Save as CSV** saves the teams with their cost centers and storage.

## Set the prices {#admin-prices}

Without prices, Meadas does not bill anything. To bill the teams, open **Administration**, **Prices**.

![The prices, as an administrator sees them](admin-prices.png)

1. Under **AI models**, click **Add model**. Enter the name of the model exactly as in the settings of the server, and the price for 1 million tokens **sent** and **received**. Click **Save**.
2. Click **Set prices from**. Enter the subscription per person, the storage that it includes, and the price of additional storage.
3. Click **Save and notify**. The managers of all teams are notified.

- These prices begin on the first day of the next month. Until then, you can **Change** or **Withdraw** them.
- The price of an AI model takes effect immediately, for new questions only.
- Once Meadas has prices, a model without a price cannot be used with the **Meadas token**. A notice reminds you.
- To stop billing, set all prices to 0, including those of the AI models.

## Costs and bills of all teams {#admin-costs}

Open **Administration**, **Costs**. The page shows what each team costs in this month, and all bills.

![The costs of all teams, their bills, and the pending tasks](admin-costs.png)

Meadas creates the bills on the first day of each month and notifies the managers, who can object for five working days. Then **Pending tasks** reminds you:

1. Click **Respond** next to an objection. Enter a **Response**. To correct the bill, enter a **Correction** and its amount. A negative amount reduces the bill. Click **Send response**.
2. When the bills are ready, click **Charge** and the month, and confirm. Charged bills cannot be changed.
3. Under **Bills**, select the **Month**, and click **Export for finance (CSV)**. The file has one line for each item, with the team, the cost center and the amount.

![A response to an objection, with a correction](admin-objection.png)

- Only bills without an open objection are charged. The others follow later.
- **View** shows a bill. Before it is charged, you can also add a correction without an objection.
- After a bill is charged, correct a mistake with a **Credit** or a service in the next bill.

## Offer a service, or give a credit {#admin-service}

1. Under **Administration**, **Costs**, click **Add service or credit**.
2. Select **Service** for work that the team pays for, or **Credit** for an amount that the team gets back.
3. Select the **Team**. Enter the **Description** and the **Amount**. The **Feedback number** is optional, and links the service to a request.
4. Click **Send to the managers** or **Add credit**.

![An offer for a team](admin-service.png)

A manager of the team must approve a service. Until then, it is listed under **Pending tasks**, and you can **Withdraw** it. A credit applies immediately.

## Find people, and make administrators {#many-people}

![A long list of people](people.png)

The list has pages, so it also works with thousands of people.

- **Search** finds people by their name, their user name or their team. You can type several words.
- **With a team**, **Without a team** and **Administrators** show only these people. The numbers say how many there are.
- **Show** finds people who are **Near or above the limit**, who have **Not signed in for 90 days**, or who are **Disabled**.
- Click the head of a column to sort the list. Click it again to turn the order around.
- Click the name of a team to open its page. There you change who is in it.

To make somebody an administrator, tick the box under **Administrator**, and confirm. Administrators can open, change and delete everything in all workspaces and teams, and see [where the assistant works](#assistant-progress). Give this role to few people. It cannot be taken away here from people who have it by the settings of the server.

**What the roles can do** shows all of this in a table. **Changes of administrators** lists who has made whom an administrator, and when.

**Save as CSV** saves the people who match.

## Feedback board {#feedback-board}

**Feedback board**, at the top of **Administration**, has the [feedback](#feedback) of everyone. You also get there with **Feedback**, **Board**. The number on the button **Feedback** includes the requests that are new or wait for an answer.

![The board with the requests of everyone](feedback-board.png)

Each column has the color of its state. The label at the top of a card says the kind, also with a color: **Bug** is red, **New feature** pink, **Improvement** light green, and **Support** light blue.

1. Drag a card to another column to change its state. The person sees it.
2. Click a card to read it, and to answer. There you can also choose the **State**, the **Priority**, who it is **Assigned to**, and the **Kind**.
3. Use the search, **Kind** and **Assigned to** above the board to see only some of the cards. The search also finds a number, such as `#12`.

![One request with its answers](feedback-request.png)

- **Waits for an answer** means that the person has written after your last answer. These cards come first in their column, then those with a high priority, then the oldest.
- The person sees the state and the comments, but not the priority and not who it is assigned to.
- Only administrators can be chosen under **Assigned to**.
- **The page where it was written** opens the same page, also a recording of this person.
- The board shows the last 200 requests that are done or declined. Search for the number of an older one, and click **Open** below the board.

## E-mails of the server {#server-mail}

At the end of **Administration** you see whether the server sends e-mails, and from which address.

- Click **Send me a test** to get an e-mail yourself. When the mail server does not take it, the reason is there.
- The test comes at once. All other e-mails come one or two minutes after something has happened. When only the test arrives, ask the person who runs the server: the file `README.md` of the project says what to look at.
- When e-mails have not arrived in the last 7 days, this box is at the top of the page.
- Without e-mails, people still find everything behind the [bell](#notifications). The file `README.md` of the project says how to set up the mail server.

## The page for developers {#for-developers}

**For developers**, at the top of **Administration**, opens a page in a new tab. It is for people who change, run or check Meadas.

![The page for developers](developer-page.png)

- It says how Meadas is built, where things are in the code, and how to add something. **Settings** has every setting of the server, and how to choose its value. **Copy** next to a command copies it.
- **Search this page** on the left finds words in it. Click the name of a file to open the file on GitHub, if you may see it there.
- Only administrators see the button and can open the page. Other people who have its address see **You cannot open this page**.
- To give it to a new developer, click **Print or save as PDF** and send the file.

## Settings of the server {#server-settings}

The installation and the login are described in the file `README.md` of the project. All settings of the server are on [the page for developers](#for-developers), under **Settings**, with how to choose each value.

# Keys {#keys}

`F1` shows all keys in the tool. Most of them are the same as in the Graphic Window of CANape.

| Key | What it does |
|---|---|
| `Ctrl` `K` | Find a command or a signal |
| `/` | Search signals |
| `F` / `Backspace` | Fit the signals / go back one zoom |
| `E` / `D` | Zoom in / out |
| `X`, `Y`, `Z` | Zoom only the time, only the axes, or both |
| `O` / `A` | Zoom only the selected signals / all |
| `K` / `H` | Save this scaling as home / go back to it |
| `B` / `L` | Stack the signals / separate lanes or one lane |
| `.` / `,` | One probe / two probes |
| `Ctrl` `←` `→` / `Shift` `←` `→` | Move P1 / move P2. With `Alt`, ten steps |
| `<` / `>` | Previous / next sample |
| `C` / `I` | Center the view on the probe / zoom to P1 to P2 |
| `N` / `Shift` `N` | Next / previous event |
| `M` / `G` | Sample points / grid on or off |
| `−` / `Shift` `−` | Only the selected signals / the others in gray |
| `Alt` `Enter` | Properties of the selected signals |
| `Shift` `X` | Decimal, hexadecimal or binary numbers |
| `Delete` / `Ctrl` `Z` | Remove the selected signals / bring them back |
| `U` | New computed signal |
| `J`, `Shift` `H`, `Shift` `Q`, `Shift` `L` | XY plot, histogram, spectrum, table |
| `Shift` `V` / `Shift` `M` / `Shift` `P` | Vehicle / video of the recording / both side by side |
| `Shift` `Space` | Play and pause |
| `S` | Displays |
| `Shift` `B` | New bookmark |
| `Shift` `K` | AI Assistant |
| `W` / `Shift` `W` | Export / import a signal list |
| `Shift` `S`, `Shift` `C`, `Shift` `R` | Save a picture, copy it, save a video |
| `Ctrl` `C` | In the trace: copy the selected rows |
| `Shift` `E` | Change this log |
| `Shift` `A` / `Shift` `O` | Compare / open more files as tabs |
| `Shift` `J` | Collaborate: work on the recording together |
| `Alt` and a click in the graph | When you work together: show the others a place |
| `Alt` `PageDown` / `Alt` `PageUp` | Next / previous file |
| `P` / `Ctrl` `Enter` | Lower panel / signal list on or off |
| `F1` / `Shift` `F1` | All keys / guide |
| `F2` | Feedback |

# Limits {#limits}

| What | Limit |
|---|---|
| Size of a recording or video, and of each file in a ZIP | 10 GB |
| Videos of a recording | 1 |
| Files in a ZIP | 500 |
| Storage of **My workspace** | 5 GB, unless your server has another limit |
| Storage of a team | 200 GB, unless your server has another limit, or an administrator has changed it |
| Workspaces of a team | 200 |
| Recordings that nobody opens | Deleted after 14 days, unless they have a pin |
| Signals in the graph | 10 without a team, 500 in a team, unless your server has another limit |
| Files as tabs | 20 |
| Folders of a workspace | 500, each with up to 10 tags |
| Recordings in one graph | 4 |
| Signals of one pattern in **Events** | 5,000 |
| Windows that work together | 50 |
| Values in one export | 10 million |
| Changes of a CAN log | 200 at once. They can add 1 million frames, and delay a message by up to 60 seconds |
| Questions to the assistant | 100 for each recording |
| Source code of a workspace | 50 versions, each with up to 50,000 files and 500 MB. A ZIP file can have 50 MB, and a source file 2 MB. From a repository, up to 500 MB are loaded |
| Answers in the [archive](#knowledge-archive) | No limit |
| Knowledge of a workspace | 5,000 entries with 150 million letters together, about 60,000 pages |
| Cases with a pattern in a workspace | 200 |
| Own [skills](#knowledge-skills) of a workspace | 50, each with 6,000 letters |
| Domains of a workspace | 20, and **General** |
| Steps and signals that prove a case | 12 steps and 20 signals |
| A document in the knowledge | 50 MB, 5,000 pages |
| Messages in **Diagnostics** | The first 100,000 |
| Open requests of a person in **Feedback** | 100 |
| Pictures in a request | 5 at once, 50 with all comments, 5 MB each |
| Stay signed in | 12 hours |

Not possible yet, among other things: LDF and FIBEX files, PCAP files, MOST and K-Line, frames of FlexRay and Ethernet inside MF4 files, and J1939 messages longer than 8 bytes.

# Questions and answers {#faq}

**I see no signals in my BLF or ASC file.**
: Attach a DBC or ARXML file, see [Attach a DBC or ARXML file](#attach). A log does not have the names of signals.

**My ByteSoup file cannot be read.**
: If it ends with `.bytesoup_lz4`, unpack it first with `unlz4 name.bytesoup_lz4 name.bytesoup`. If Meadas says that ClassInfo is missing, the file was recorded without the description of its data: record it again with it. If the server cannot read ByteSoup files, ask the person who runs Meadas.

**My ByteSoup recording is much too long, and I see no curves in it.**
: Some of its samples have a wrong time, so the curves are very narrow, at the start or end of the graph. When it is only a few samples, Meadas moves them to the start or end of the recording, and a [note](#notes) names their interfaces. When there are many, the note says where nothing was recorded. Click **Go to the data at …** in the lane of a signal to see its curve.

**The wrong DBC file was attached by itself.**
: Detach it. It does not come back in this recording, and new recordings do not get it on this channel until you attach it by hand again.

**My video is “Waiting for the recording”.**
: There is no recording with the same name in this workspace. Upload it, or open the right recording, then **Video**, and click **Use it**.

**The video moves in steps when I drag the probe.**
: The camera has saved a whole picture only every few seconds, and the browser has to calculate all others from it. Let go of the probe, and the right picture comes.

**I have a new version of a DBC or ARXML file. What has changed?**
: Open **Databases** above the list of files, and compare both, see [Compare two databases](#compare-databases).

**My recording is gone.**
: It was probably deleted because nobody had opened it for 14 days. Upload it again, and set the pin. If somebody deleted it by hand, look into **Recently deleted**.

**Nobody can join when I collaborate.**
: The others must be able to open the recording. Share its workspace with them, see [Share a workspace](#share). **Can view** is enough. They can also open your link and click **Request access**. You see the question on the page with all files.

**I do not see what the others see any more.**
: You have changed something yourself, so the bar at the top says **You are working independently**. Click **Follow** there.

**I cannot share, keep a recording or create a workspace.**
: You are in no [team](#teams) yet. Click **Join a team**. **My workspace** can never be shared: move the recording to a workspace of your team.

**Some signals in the graph have a lock.**
: Without a team, you see a limited number of signals at once, see [How many signals you see without a team](#signal-limit). Remove a signal to see the next one, or [join a team](#join-team).

**I get no e-mails.**
: Click your name at the top right. When **E-mails to** is missing there, your server does not send any. Else tick what you want to hear about. You get none when you have read the notification in the tool already, or when somebody else has answered the request. Look into the folder for junk e-mails too: the subject starts with `[MEADAS]`.

**I cannot upload any more.**
: Your storage is full. Delete recordings that you do not need any more. What is under **Recently deleted** does not count. In a workspace of a team, the storage of this team counts. An administrator can give it more.

**I cannot find a recording.**
: It can be in a [folder](#folders) or in another [workspace](#workspaces). The search looks in all folders of the workspace that is open.

**A curve looks different from my other tool.**
: Zoomed out, a curve is drawn from fewer points, with the highest and lowest values kept. Zoom in to see each sample. Probes, statistics, events and exports always use the original samples.

**The counter or checksum of my message is not checked.**
: Look into **Bus health**, **Counters and CRCs**. If the signal is not in the list, add its name in **Counter and CRC names**. If the result is unknown, choose the algorithm.

**“Diagnostics” finds nothing, although a tester was connected.**
: The logger must have recorded the channel of the tester. If you know the CAN IDs, enter them in **Identifiers**. Encrypted diagnostics over Ethernet, and CAN with an address in the first byte of each frame, cannot be read yet.

**A bus off is shown as “Unknown state”.**
: BLF files only hold a code for it that is not publicly described. Save the log as ASC to see its name.

**The path of the car is mirrored, or the car drives forwards when it should go backwards.**
: Under **Vehicle**, **Signals**, change **Positive yaw rate**, or click the pencil next to the gear and choose which number is reverse.

**“Vehicle” says that there is no picture of the car.**
: The message above it says why, for example that the signal for the speed has no numbers, only texts. Choose another one under **Signals**.

**I do not see “AI Assistant”.**
: It needs an AI that your administrator has connected, and you must be in a [team](#teams). The [knowledge](#knowledge) works without it, under **Share** of the workspace.

**Can I close the browser while the assistant works?**
: Only with the [team token or the Meadas token](#ai-token-server). The answer is in the recording when you come back. With [your personal token](#ai-token), leave the recording open: the assistant waits when you close it, and goes on when you open it again.

**Meadas says “There is no such ticket, or your account in Jira may not read it”.**
: Open the ticket in Jira with the same account. If this does not work, ask for access there. If it works, check the key, see [Ask about a Jira ticket](#assistant-ticket).

**My recording was deleted. Where is the answer of the assistant?**
: Open **Knowledge** under **Share** of the workspace, and click **Archive**. When you have deleted the recording yourself, the answer comes there after 7 days. Until then, bring the recording back with **Recently deleted**.

**Does the assistant learn from our conversations?**
: Not by itself, because nobody has checked them. It learns when somebody clicks **This was it** below a cause, or **Keep** below a rule or a term. You do not have to write anything, see [What is saved, and what the assistant learns from](#knowledge-saved).

**An entry is in the wrong domain. Does the assistant still find it?**
: Yes, only a bit further down. To correct it, open the entry and choose another **Domain**, see [Domains](#knowledge-domains).

**The assistant does not find my signals.**
: Attach a DBC or ARXML file first. Then look at the top of the answer: if it says **Look only in**, the assistant did not see the other messages. Click **New question**, empty this field, and ask again. If the names are hard to guess, write them into your question, or add a rule such as “KBI_angez is the speed”.

**3D is slow.**
: It needs a graphics card. Use **Around the car** instead.

**Copying a picture does not work.**
: Browsers allow it only on pages with HTTPS. Save the picture instead.

# Sample recordings {#samples}

Meadas has recordings to try everything. They are invented, so you can use them for training and demonstrations. Everyone can open them, also without a team.

1. Click **Examples** above your recordings. It is always the first folder, and the first line in the menu with the workspaces.
2. Click a recording. The DBC file and the names of the diagnostics are there already.
3. **My recordings** takes you back.

![The examples, which everyone can open](examples.png)

Nobody can change, move or delete the examples, not even an administrator. They have no date in **Deleted on**, and do not count for your storage. To change something, for example to add bookmarks, download a recording with the arrow in its row and upload it to your own workspace.

The drives with a BLF file have a video. It shows the same drive through the windscreen:

1. Open the recording and press `Shift` `P`. The car is on the left, and the video on the right.
2. Move P1 to one of the times below, or click the play button.

The videos are made by a computer. They show no real places and no real people.

| Recording | Good places to look at, in seconds |
|---|---|
| `vehicle.blf` | Hard stop for a pedestrian, and a wheel locks (65 to 68). Parking backwards, while a car crosses behind (77 to 87) |
| `city.blf` | A child runs onto the road, and the car brakes by itself (59 to 62). Red light and green arrow (28 to 35). Electric car |
| `city.mf4` | The same drive from inside the control unit of the driver assistance. Click **Open with city.mf4** next to `city.blf`. At 60, the software asks for -9 m/s², but the bus says -8.5 |
| `motorway.blf` | A car cuts in (37). A car in the blind spot (11). End of a traffic jam (60) |
| `country_road.blf` | Overtaking (28). Fog (38 to 48). Deer on the road (54). Low sun (86 to 93). A train crosses (114). Faults of the camera and the radar (40 to 66) |
| `roadworks.blf` | The car steers around a lost box (57 to 60). Leaves the lane (46). A car behind brakes late (94) |
| `parking.blf` | Leaves a parking place (4 to 22). A door opens in front of a bicycle (59 to 62). Electric car |
| `diagnostics.blf` | Needs no DBC file. Open **Diagnostics**: 11 DTCs are read (12) and cleared (18), one of them comes back (27), an ECU does not answer (21), an answer with a lost frame (24.8), a software download (30 to 35) |
| `diagnostics_ethernet.blf` | Diagnostics over Ethernet. Open **Diagnostics**: two DTCs are read (4) and cleared (5.4), one of them comes back (16.5), engine speed and vehicle speed as curves (7 to 16), an ECU that cannot be reached (20), an answer with a lost frame (21) |

The files are also in the project, in the folder `docs/example`. For your own cars, there are empty mapping tables: `docs/vehicle_mapping_template.csv` for one sensor, and `docs/vehicle_mapping_template_sensors.csv` for several.

## Try the source code {#samples-code}

**Examples** also has the software of an invented control unit, **Driver assistance 2.4.1**. It is written in C and fits to the recordings. The version before, **2.3**, is there too, to compare them. Everyone can read it, and who can use the AI can ask about it.

1. Open one of the recordings below in **Examples**, and click **AI Assistant**.
2. Under **Source code**, choose **Driver assistance 2.4.1**.
3. Enter a question from the table, and click **Ask the assistant**.
4. Compare the answer with the last column. So you see how good your AI is.

![A question about the sample software](examples-code.png)

| Recording | Question | The right answer |
|---|---|---|
| `country_road.blf` | The camera works. Why does the FCW report a fault from 60 s on? | A fault in the software: `Fcw/Fcw.c:10` has “or” instead of “and” |
| `country_road.blf` | The FCW warns at 53.7 s, but nothing is ahead. Which place in the software has set it? | Only `Fcw/Fcw.c:49` is left, for somebody from the side. To be sure, `PathIsCrossed` must be recorded |
| `country_road.blf` | FCW_Status becomes Active at 92.6 s. Which place in the software has set it? | `Fcw/Fcw.c:30`, for something ahead |
| `country_road.blf` | Does the FCW ever report a fault when it should still work? | Yes, from 60 to 66 s: only the radar has failed. `Fcw/Fcw.c:10` has “or” instead of “and” |
| `country_road.blf` | FCW_Status is Fault from 60 to 66 s. This was not so with version 2.3. Which change is the reason? | `Fcw_HasFault` had “and” in version 2.3. The other changes, such as the new limit `FCW_TTC_EARLY`, have nothing to do with it |
| `vehicle.blf` | FCW_Status becomes Active at 65.1 s. Which place in the software has set it? | `Fcw/Fcw.c:43`, because the car turns |
| `roadworks.blf` | Why does the AEB not brake at 58.2 s? | It works as it was meant: the driver steers around the box with the help of the AES, so the AEB waits (`Aeb/Aeb.c:14`) |

Click **Source code** below the questions to search and read the code yourself. This also works without an AI. Everybody can see the questions that you ask in the examples.
