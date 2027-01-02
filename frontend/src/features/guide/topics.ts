import { run, type Command, type BottomPanel, useLayout } from '../workspace/shortcuts'
import busHealth from './pictures/bus-health.webp'
import diagnostics from './pictures/diagnostics.webp'
import events from './pictures/events.webp'
import exporting from './pictures/export.webp'
import files from './pictures/files.webp'
import rule from './pictures/rule.webp'
import signals from './pictures/signals.webp'
import timeout from './pictures/timeout.webp'
import trace from './pictures/trace.webp'
import values from './pictures/values.webp'
import vehicle from './pictures/vehicle.webp'

export interface Topic {
  id: string
  title: string
  picture: string
  manual: string // the part of the user manual about it
  steps: string[] // the numbers in the picture. **Bold** is what is written on the screen
  tips: string[]
  canLogOnly?: true
  open?: { label: string; run: () => void } // goes to the place in the open recording
}

const panel = (bottom: BottomPanel) => () => useLayout.setState({ bottom })
const command = (name: Command) => () => run(name)

export const TOPICS: Topic[] = [
  {
    id: 'start', title: 'Open a recording', picture: files, manual: 'recordings',
    steps: [
      'Click **Upload**, or drop files anywhere on the page: MF4, MDF, BLF, ASC or ByteSoup (BS), also in a ZIP file or a folder.',
      'Is there a video of the drive? Give it the same name as the recording, and upload it too. It is then in the tab **Video** of the recording.',
      'When the file was read, click its name to open the recording. It gets a tab at the top, and **All files** goes back to the list.',
      'The pencil renames a recording, and the pin keeps it. Others are deleted some time after they were last opened, see **Deleted on**.',
      'Click the name above the list to choose a workspace. **My workspace** is only for you, and the others belong to your team. **Share** opens one for the whole team, for chosen people, or for everybody with a link, and **Access keys** there lets a test bench upload by itself.',
    ],
    tips: [
      'No recording at hand? **Examples**, always the first folder, has sample recordings with videos. Everyone can open them, and nobody can change or delete them.',
      'Every new recording is checked by itself. The text below **Ready** says how much was found, in bold when there is something to review, and a click shows what. **Checks** above the list says what is checked.',
      '**Join a team**, on this page and behind your name at the top right, gives you workspaces together with others, more signals at once, sharing, the pin and the AI. You can also create a team with its cost center. The name of your team above the list opens its page. Managers find the costs, the bills and the AI token of the team there.',
      'The bell at the top right says what is new: an answer, somebody who shares with you, or who asks you for something. Click your name beside it to choose which e-mails you get.',
      'New in the team? **Share**, then **Knowledge** has what your colleagues know, and its **Overview** says what to read first. Open **Knowledge Center** to search contributions from other teams. Before others can read an entry, Meadas looks for confidential text in it. **Recurring problems** shows cases of several teams about the same problem, and what they teach together. **Numbers** shows how often the first causes were right.',
      '**New folder** makes a folder with a color and tags, which everybody in the workspace sees. Drag recordings into it. The search looks in all folders. The **AI Assistant** compares a recording with those of the same folder or tags first.',
      'Above the list, show only one **Type**, some dates, or where the **Checks** have found something. **Sort by** changes the order.',
      'Tick several recordings to open them all at once with **Open in tabs**, or to move, keep or delete them together. **Recently deleted**, in the menu with the workspaces, brings them back.',
      'The arrow in the row of a recording downloads the file as it was uploaded. The viewer does not change it, but deletes it some time after it was last opened, so keep your original file.',
      '**Databases** above the list opens the DBC, ARXML, KCD and SYM files of the workspace, or of another one that you choose at the top of the page. It also shows what is different between two versions, also for only one node, and which displays and checks need new names. Colleagues can review it with comments, and **Collaborate** goes through it together.',
      'Something is wrong or missing, or you need help? **Feedback**, at the top of every page, sends it to the administrators, also with pictures. You find their answers there under **Your requests**.',
    ],
  },
  {
    id: 'signals', title: 'Draw and measure signals', picture: signals, manual: 'graph',
    steps: [
      'For a BLF or ASC file, or an MF4 file with frames of a bus, the files of the library that fit are above the signals: click **Attach**, or **Attach all** for several files. For a new file, click **Attach file**. It goes to the channel where it fits. A DBC describes CAN, an ARXML file also LIN, FlexRay and Ethernet. Without one there are no signal names. Later recordings with the same messages get the same file automatically. When a newer version of it fits better, **Replace** is below its name.',
      'When an ARXML file describes container PDUs, each PDU in them has its own entry in the list, for example **CAN 1 container**.',
      'Search for a signal. `*alive*` finds every name with “alive” in it.',
      'Double-click a signal to draw it. Ctrl or Shift selects several.',
      'Drag **P1** to read the values there. **2 probes** in the toolbar adds **P2** and the difference.',
      'The round play button below the graph, or `Shift` `Space`, moves P1 through the recording.',
      'The wheel zooms the time, dragging zooms to a rectangle, and a double-click shows everything again.',
    ],
    tips: ['The **+** next to the tabs opens more files. `Ctrl` and a click on a name in the list opens the file in a new tab of the browser. The tabs, or `Alt` `PageDown`, change the file, and the button with the numbers, such as **3 / 10**, lists all open files. With **Same signals and view**, the signals and the time stay the same.', 'Removed too much? `Ctrl` `Z` brings signals back.', '`Shift` `S` saves the graph as a picture, `Shift` `R` as a video in which P1 moves.', 'Names are cut? Drag the line between the names and the curves.', '`F` fits the curves into their lanes, `Backspace` goes back one zoom, and `F1` shows all keys.'],
    open: { label: 'Search signals', run: command('search') },
  },
  {
    id: 'trace', title: 'Look at frames', picture: trace, manual: 'read-trace', canLogOnly: true,
    steps: [
      'Open **Trace**. **Chronological** shows every frame, **Fixed position** one row for every ID, or for every value of a multiplexer, and for every PDU of a container.',
      'Filter by ID or message name, several with a comma: `0x100, Vehicle*`. **Messages** lists all of them to tick.',
      'Click a row: P1 goes there. The small arrow opens the frame, with all bytes and signals.',
      'Click a signal to see its place: a box marks its digits in the data, in every frame of this message. **Draw** adds it to the graph.',
    ],
    tips: [
      'Right-click a row to show only this message, hide it, draw all its signals, or compare it with the selected frame. **Change this message** makes a new log with other values, or without the message. `Alt` `↓` goes to the next frame of the same message.',
      'Bold bytes changed since the frame before with the same ID. Gray ones are the same.',
      'Double-click left of a row to write a comment. Later, the symbol there shows the text.',
      'To see less, click **Filter** and choose **Changed only**, or **Changed, except counters and CRCs**. **Errors only** and the direction are there too.',
      '**Δt** is the time since the frame before, **Δt ID** since the frame before with the same ID. Shift+click a second row to measure the time between two frames.',
      'Shift+click also selects all rows between, and `Ctrl` and a click one more row. `Ctrl` `C` copies them for Excel, and **Export** saves them as CSV, BLF or ASC.',
      'In **Fixed position**, the pin in front of a row keeps it at the top, also when the filter hides its message. The pins are kept for each recording.',
      'The symbol with the arrow at the right end of the tabs opens the trace in its own window, for example next to **Diagnostics** or on a second screen.',
      '**Columns** above the rows, or a right-click on the header, chooses the columns: **Send node**, **Date and time**, **Data as text** and **Comment of the database** too.',
      '**Ch** is the channel: 1 for CAN, L1 for LIN, F1 for FlexRay, E1 for Ethernet. P1 has the PDUs and SOME/IP messages that are inside the frames of E1, and these have the signals.',
      'The ID of FlexRay is the slot, A or B, and the cycle in brackets. In **Fixed position**, all cycles of a message are one row.',
      'Click the name of a column to sort. **Δt ID** shows the longest gaps first. A third click restores the default order.',
      'To find bytes in the data, enter them in **Bytes**: `8B 30`, `8B ?? 30` for any byte between, `2: 8B` for byte 2. Enter goes to the next frame.',
      'With **Link to probe** the trace follows P1 when you move it in the graph.',
    ],
    open: { label: 'Open the trace', run: panel('trace') },
  },
  {
    id: 'bus', title: 'Check counters and CRCs', picture: busHealth, manual: 'counters', canLogOnly: true,
    steps: [
      'Open **Bus health**. The whole recording is checked by itself, with the attached DBC and ARXML files.',
      '**Counters and CRCs** lists every counter and checksum with its result, also those of the PDUs in containers. **(ARXML)** marks a checksum whose profile and Data ID are from the ARXML file.',
      'Click a row to go to its first fault. **Draw** adds the signal to the graph too, **Trace** shows the frames of the message there.',
      'A counter is not in the list? Enter its name in **Counter and CRC names**. `*AliveCtr` stands for all names with this end.',
    ],
    tips: [
      '**Wrong**: the counter stands still or jumps although no frame is missing, or the CRC does not fit the data.',
      '**Frames lost**: the counter skips as many values as there are frames missing.',
      '**Cannot be checked**: the result says why.',
      '**Algorithm**, in the row of a checksum, shows how it is calculated, with frames of the recording. Choose a standard such as **E2E P01** and enter the Data ID, or choose **New algorithm …** and add the one of your customer. It gets a name.',
      '**Apply an algorithm**, above the list, uses one algorithm for many messages. It is tried with each of them. Tick some messages, or all, and click **Apply to … messages**. If each message has its own Data ID, paste two columns from Excel: message and number.',
      '**Findings** of the kind **Unlike database** are messages with another cycle time or length than the DBC or ARXML file says, those that were never sent, and IDs that no file has.',
      'The arrow above the list saves it as a CSV file, for Excel or a report.',
      '**Bus load** is for CAN. It shows the bit rate and the sample point when the log has them. If not, choose the bit rate there.',
    ],
    open: { label: 'Open the bus health', run: panel('bus') },
  },
  {
    id: 'timeout', title: 'Find missing frames', picture: timeout, manual: 'findings', canLogOnly: true,
    steps: [
      'Open **Bus health**, then **Findings**.',
      '**Report from** says how many frames must be missing.',
      'Click **Timing** above the list to see only the timeouts. The red marks show where in the recording they are. Click a mark or a row.',
      'P1 stands at the start of the gap, and with **2 probes** P2 at its end.',
    ],
    tips: ['**Messages** shows the cycle time and the longest gap of every message, next to the planned one. Click **Findings** or **Longest** there to see the worst first.'],
    open: { label: 'Open the bus health', run: panel('bus') },
  },
  {
    id: 'diagnostics', title: 'Read trouble codes (DTCs)', picture: diagnostics, manual: 'dtcs', canLogOnly: true,
    steps: [
      'Open **Diagnostics**. Requests of a tester and the responses of the ECUs are found by themselves, for UDS on CAN, CAN FD and Ethernet (DoIP). No file is needed.',
      'Click **DTCs** to see each trouble code of every ECU once. **Messages** has all requests with their responses.',
      'Click what you look for above the list, such as **Back after clearing**. The numbers say how many there are.',
      'Click a DTC to see its history on the right: each new status, and when it was cleared.',
      'An ECU on CAN is missing? Enter its CAN IDs in **Identifiers**. A yellow line says that only these are read, until you click **Find automatically** in it.',
    ],
    tips: [
      '**Message** in the history opens the message with all its bytes, and **Trace** its frames. The symbol next to **Trace** opens them in a second window, so that you see both. Then a click on a row in **Messages** moves the trace too.',
      '**no longer reported** means that the tester has asked for the DTC, and the ECU did not name it. **later not asked for** means that nobody knows.',
      '**Messages** also shows the bytes of each request and response. **Columns** above the list shows and hides columns, as in all tables. Drag the borders in the header to change their widths.',
      'In **Messages**, **Negative**, **No answer** and **Damaged** above the list say how many there are. Click one to see only these.',
      '**Names** reads a PDX, ODX-D or CDD file of your ECUs, or a CSV file, with the names of DIDs and DTCs and the units of the data. Without it, most data stay as bytes. A CSV file can also say which bytes and bits of a response are which value.',
      'With such a file, numbers that the tester has read are signals too. Click a response to 0x22 in **Messages**, then **Draw** above its bytes.',
    ],
    open: { label: 'Open the diagnostics', run: panel('diagnostics') },
  },
  {
    id: 'rule', title: 'Make your own check', picture: rule, manual: 'quick',
    steps: [
      'Select a signal and click **fx** above the list.',
      'Pick a quick formula, for example **Counter wrong**, **Timeout** or **Outside limits**.',
      'The formula is written for you, and you can change it. It is 1 where something is wrong.',
      '**Add and find** draws the new signal and lists every place in **Events**.',
    ],
    tips: ['The pencil next to the signal changes the formula later.'],
    open: { label: 'New computed signal', run: command('compute') },
  },
  {
    id: 'events', title: 'Find a value', picture: events, manual: 'events',
    steps: [
      'Open **Events**.',
      'Choose a signal and a limit. **Add condition** combines several.',
      'Enter how long it must last, or leave 0.',
      'Click **Search**.',
      'Click a result: P1 goes there, and with **2 probes** P2 to its end. `N` goes to the next one.',
    ],
    tips: [
      'To check many signals at once, type a name such as `*_Status` instead of choosing a signal, and a state such as `Failed`. The result says for each signal how often it happened.',
      '**Save as check** runs the search in every new recording of the workspace, and the list of files shows how often it happens.',
      '**Save as case** also saves the cause and the fix. When the same pattern is in a new recording, they are shown above its graph. **Match** says whether it is about the same vehicle, version and signals.',
      '**Search in other recordings** finds the same in as many files as you tick, also when their signals have other names or units.',
      '**Statistics** gives minimum, maximum and mean of this time.',
      '**AI Assistant** answers why something happened, if your server has an AI. It searches the recording and the **Knowledge** of your workspace and published contributions from other teams, and shows what it relies on. The colors say whether this comes from the recording, the knowledge, other recordings or the source code. Below the answer, you can ask more, as in a chat. Your questions use the token that a manager of your team has selected. You can also enter a personal token for the AI under your name, or sign in with GitHub to use GitHub Copilot if your server has it. With a personal token, leave the recording open while it works. The list of files shows how far it is.',
      'Your question can mean different things? Then the assistant asks you before it goes on. Click an answer or write your own, then click **Answer**. **Continue without an answer** lets it take what is most likely, and after 10 minutes it does this by itself. Under **Clarifying questions** you choose **Always ask first** if it shall ask until the problem is clear, or **Never ask**. You know something about **Open points** in an answer? Click **Answer** next to it.',
      'Is there a ticket for the problem, and has your server a Jira? Write its key into **Jira ticket** and click **Read the ticket**. The assistant begins with its description, history and comments. If it has several issues, click **Find the issues** and tick those that you want to ask about. You can add up to 2 more tickets. Everybody in the workspace can then read them with the answer.',
      'Are your requirements in **Knowledge**, as Excel or CSV? Then Meadas searches them for every question. To check one, ask with its ID, for example “Does this drive meet BRK-12?”. The answer says which ones are met, not met, or cannot be checked, and why. Compare the conditions with the text, because an AI has written them. Has the file the mark **Status unclear**? Open it, and say which requirements do not count.',
      'Have you solved many problems before, in Jira? Export the tickets as CSV, and click **Add documents** in **Knowledge**. Then the search and the assistant find old tickets that look like the new problem. **Find cases in tickets** lets the AI make a short list of solved cases from them, and you keep the good ones. It can also read the change on GitHub or Bitbucket that a ticket has a link to, and keeps the code of the fix with the case.',
      '**Connections** in **Knowledge** shows which causes, signals and trouble codes belong together, in all entries and answers. **Contradictions** shows entries that do not fit together, such as two limits for the same voltage. Correct one, mark it as outdated, or say why both are right.',
      'You have tried the fix of a case? Open the case, and click **It worked**, **It did not work** or **The problem came back** below **What became of the fix**. Write the vehicle and the version too. Then others know when it helps.',
      '**Skills** in **Knowledge** say how to look for the reason of a kind of problem. The assistant follows those that fit, or the one that you choose under **Skill**. Write down how your team does it: click **New skill**, try it in a recording whose cause you know, then click **Release for everyone**. Was the assistant wrong, and you know the real cause? Then **Learn from incorrect answers** lets the AI propose a skill, and you correct it.',
      'When you know what it really was, click **This was it** below the cause, or write a few words into **Other cause**. Meadas writes the whole case for you, and you can correct it later. You only know it days later? Then Meadas asks you **Actual cause** above the list of files. The assistant only learns from what people have confirmed.',
      '**For the next time** below an answer proposes what also helps with other recordings, such as limits and normal values. Click **Keep** when it is right. **Similar in the knowledge** shows rules that say nearly the same, or something else. **Find rules and terms** looks for more.',
      'With **Source code**, the assistant also reads the software of your control unit, and checks its conditions with the recording. When several places set the same state, ask which one has set it. Without a time, ask whether the software always does what it should. With two versions of it, ask which change is the reason. **Open in the code** above the lines in an answer opens their file. **Add another project** takes the software of up to 5 control units or repositories together. Import the software under **Source code** above the list of files, from a folder, a ZIP file, GitHub or Bitbucket, or drop its folder there. **Examples** has sample software to try it.',
      'Right-click a signal and choose **Show in the source code** to see what sets it. The code shows the values at P1. **Show it next to the graph** puts the code beside the curves, and `Ctrl` `F` finds a text in the file. **Compare** next to a version says what has changed. **Share** next to a project lets another workspace use it too, without a second import.',
      'A label next to a cause says whether it was tested: **Fits, begins first**, **Fits, same time**, **Fits only partly**, **Begins later** or **Does not fit**. Click it to see how often the cause was there when the problem began. Name the time in your question, such as “at 60 s”: then Meadas first looks at what has changed there.',
      '**Report** puts the answer on one page with its curves, to print, or to attach to a ticket.',
    ],
    open: { label: 'Open the events', run: panel('events') },
  },
  {
    id: 'values', title: 'Look at the values of a signal', picture: values, manual: 'values',
    steps: [
      'Select a signal and open **Histogram**. It shows how long the signal had which values, or was in which state.',
      '**P1 to P2** counts only the time between the probes, **Samples** counts the samples instead of the time.',
      'Click a bar: **Events** lists every time with these values.',
      '**Spectrum** shows which frequencies are in the signal, for example of a vibration.',
      '**Table** lists the recorded samples as rows. Click one to put P1 there.',
    ],
    tips: [
      'Double-click a signal in the legend and enter **Limits**: a line shows each of them, and the curve is red beyond. **Find every time beyond the limits** lists them in **Events**.',
      'Counters and status bytes are easier to read as hexadecimal or binary numbers: click **123** in the toolbar, or press `Shift` `X`. It changes the selected signals, or all.',
      'In **Table**, one row for each **change** of a state shows at once what the other signals were then. Gray values are from an earlier sample.',
      '**Statistics** has minimum, maximum, mean, RMS and standard deviation. Click the name of a column to sort, or copy all of it for a report.',
      'A signal that is only sent when it changes is not suitable for a spectrum. The viewer warns when much of the time has no samples.',
    ],
    open: { label: 'Open the histogram', run: panel('histogram') },
  },
  {
    id: 'vehicle', title: 'See the car and the traffic', picture: vehicle, manual: 'vehicle',
    steps: [
      'Open **Vehicle**.',
      'Check the suggested signals, or load the mapping file of your car. The best path comes from GPS, the four wheel speeds and the yaw rate together. At least a speed or GPS is needed.',
      'Click **Keep these signals**. Later recordings with these names use them too.',
      'Click the play button below the graph, or press `Shift` `Space`: P1 moves in the graph, and the car drives.',
      '**Around the car** shows other road users, lanes, traffic signs and lights. **3D** shows the same from behind, from the seat of the driver, from the side or from above: drag to turn it. **Path** shows the whole way: click it to put P1 there. Turn the mouse wheel to zoom.',
    ],
    tips: [
      '**Car parts** shows which part of the car a signal belongs to. Click a signal in the list, and a line points at its part. Click a part, and the list shows its signals. **Take apart** moves the parts away from each other.',
      '**Side by side**, or `Shift` `P`, shows the video of the recording next to the car. Both play together.',
      'Point at an object to see which signals it comes from. A click opens them in the list, and from there they go into the graph.',
      'Click the name of an input, such as **Speed**, for its specification: definition, unit, range and values. Choose the signal that fits to it.',
      '**Large window** above the list of signals shows all inputs in several columns. **Find an input or a signal** shows only those that fit.',
      '**Save mapping** gives a table for Excel with every input. Write the names of your signals in it, then use **Load mapping**. One row with `Obj{n}_DistX` is enough for all objects.',
      'For other road users, open **Other road users** under **Signals** and choose the signals of one object. The other objects are found by their names.',
      '**Functions of the car** has ACC, AEB, FCW, blind spot warning and others. What they do at P1 is written in the picture, and a warning lights up at its side of the car.',
      '**Dashboard** switches the instruments below the picture on or off: speed, engine speed (or the power of an electric car), fuel or battery, temperatures, mileage, date and time, ACC with its set speed and time gap, all warning lamps, and which door is open. The arrow in its corner makes it larger, with the road, or slim again. It is in a video too.',
      '**New sensor** adds one more radar or camera, with its own signals and its place on the car. **Around the car** then shows which sensors see the same thing, and how far they are apart.',
      'Click an object in the list for everything that the sensor says about it. A note there says when a sensor is blind or too hot.',
      '**Lamps of the car** under **Signals** has the turn signals, the headlights and the fog lights. They are lit in the picture when their signal says so.',
      'A wheel that locks or spins is red. The speed is then taken from the other wheels.',
      'Without GPS the error of the path grows with time. It is good for single manoeuvres, not for a whole drive.',
      'If the path is mirrored, change **Positive yaw rate** under **Signals**.',
    ],
    open: { label: 'Open the vehicle', run: panel('vehicle') },
  },
  {
    id: 'files', title: 'Export and import', picture: exporting, manual: 'export',
    steps: [
      'Select signals in the graph: click one, with Ctrl several. Then click **Export**.',
      'Choose **Selected** or **All in the graph**.',
      '**CSV** and **MF4** hold the samples. **Signal list** holds only which signals they are, with lanes, colors and formulas.',
      '**Import** opens a signal list with any other recording and adds its signals to the graph.',
    ],
    tips: [
      '**Collaborate** is for working on the recording together. The others see your signals, probes and panels, and where you point. Who wants to show something clicks **Request control**. `Alt` and a click in the graph says “look here”. **Copy link** in the bar at the top is for those who can open the recording.',
      'Import also reads a text file with one signal name in every line, for example from Excel. Write `Message.Signal` when several messages have the same signal name.',
      '**Displays** saves the graph under a name for the workspace, with the filter of the trace, the search in **Events**, and the choices in the other panels, such as **Bus health** and **XY plot**. A signal list is a file that you can send to others.',
      'The star next to a display lets it open by itself with every new recording, for everyone in the workspace. Only who can share the workspace can choose it.',
    ],
    open: { label: 'Import a signal list', run: command('import') },
  },
]
