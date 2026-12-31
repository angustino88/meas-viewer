/**
 * Stands in for the AI, so that the pictures are always the same and nothing is sent anywhere. It knows the few
 * questions that the pictures need, and looks up the numbers of the signals in the list that it gets.
 */
import { createServer } from 'node:http'

/** Words in the question → signals and why. What a real AI says depends on its model. */
const DESCRIBED = [
  [/brak/i, [
    ['BrakePedalPressure', 'Pressure from the foot of the driver on the brake pedal'],
    ['BrakePressure', 'Pressure in the brakes, also when the car brakes by itself'],
    ['BrakePressed', 'Whether the driver touches the brake pedal'],
  ]],
]
/** Inputs of the vehicle view → signals of the car with other names, see setup.mjs */
const INPUTS = {
  speed: 'v_Fzg_angez', yaw_rate: 'PsiPunkt', steering: 'LRW_Winkel', brake: 'Bremse_betaetigt', gear: 'Fahrstufe_ist',
  acceleration_x: 'ax_Fzg', acceleration_y: 'ay_Fzg',
}
/** Signals of a search → signals of the car with other names */
const SAME = { VehicleSpeed: ['v_Fzg_angez', 'German for the displayed speed of the vehicle'], BrakePressed: ['Bremse_betaetigt', 'German for: brake is pressed'] }

/** The line of a signal in the list, as the AI has to copy it. */
function lineOf(list, name) {
  const line = list.find((x) => x.split('|')[1]?.split(' (')[0] === name)
  return line && { signal: name, number: Number(line.split('|')[0]) }
}

const BRAKES = 'Chassis and brakes'
/** What the assistant does in its picture, step by step. The results are real: the tool calculates them. */
const STEPS = [
  () => ({ action: 'search_knowledge', text: 'wheel locks ABS slip braking', domain: BRAKES, why: 'Has the team seen this before, and how much slip is allowed?' }),
  () => ({ action: 'find_signals', text: 'wheel speed', why: 'The speeds of all wheels show which one locks.' }),
  () => ({ action: 'find_signals', text: 'brake pressure', why: 'The pressure shows how hard the car brakes.' }),
  (S) => ({
    action: 'find_events', why: 'When is the front left wheel much slower than the front right one?',
    conditions: [{ signal: S('WheelSpeedFL'), operator: '<', value: '10' }, { signal: S('WheelSpeedFR'), operator: '>', value: '12' }], signals: [S('BrakePressure'), S('WheelSpeedRL')],
  }),
  () => ({ action: 'what_changed', start_s: 66.4, end_s: 67.2, why: 'What else is different at this moment, for example the brakes?' }),
  (S) => ({
    action: 'other_recordings', why: 'Does it also happen on other drives with this car?',
    conditions: [{ signal: S('WheelSpeedFL'), operator: '<', value: '10' }, { signal: S('WheelSpeedFR'), operator: '>', value: '12' }],
  }),
  () => ({ action: 'find_signals', text: 'outside temperature', why: 'Was the road perhaps icy?' }),
  (S) => ({ action: 'statistics', signals: [S('OutsideTemp')], why: 'Was it so cold that the road could be slippery?' }),
  () => ({ action: 'finish', why: 'The results answer the question.' }),
]
const REPORT = (S) => ({
  summary: 'The front left wheel locks twice in the hard stop, at 66.5 s and at 67.1 s: it turns with less than 10 km/h, while the front right one still has more than 12 km/h. The ABS ends it each time after 0.2 s at most. It did not happen on the other drives.',
  causes: [
    { title: 'Less grip at the front left wheel', likelihood: 'medium', why: 'Only this wheel loses speed, although the brakes get the same pressure. The team has solved a case with the same picture: a worn tire.', evidence: ['E1', 'E4'] },
    { title: 'The driver and the EBA brake harder than the road allows', likelihood: 'low', why: 'The pressure is high, but then the front right wheel should lock too.', evidence: ['E4', 'E5'] },
  ],
  advice: [
    { kind: 'fix', text: 'Compare the front left tire with the right one, and replace both when the tread differs.', why: 'This has helped in the solved case.', evidence: ['E1'] },
    { kind: 'test', text: 'Repeat the stop on the same road with the front wheels swapped.', why: 'If the right wheel locks then, it is the tire.', evidence: [] },
  ],
  offers: [
    { kind: 'signals', title: 'Both front wheels in the hard stop', signals: [S('WheelSpeedFL'), S('WheelSpeedFR'), S('BrakePressure')], start_s: 65, end_s: 69 },
    { kind: 'events', title: 'Every time this wheel locks', conditions: [{ signal: S('WheelSpeedFL'), operator: '<', value: '10' }, { signal: S('WheelSpeedFR'), operator: '>', value: '12' }] },
    { kind: 'formula', title: 'Slip front left', formula: `100 * (1 - ${S('WheelSpeedFL')} / max(${S('WheelSpeedFR')}, 1))`, unit: '%' },
  ],
  open: ['It was 3.5 °C outside. Whether the road was slippery is not known, because the recording has no signal for it.'],
  domain: BRAKES, learned: [LESSONS[0], LESSONS[2]],
})
/** A question about a fault in the invented software of docs/example/software. Its conditions are really calculated on the recording. */
const PLACE = 'Fcw/Fcw.c:10'
const IN_CODE = {
  steps: [
    () => ({ action: 'find_signals', text: 'FCW_Status Radar_Fail Cam_Fail', why: 'The state of the FCW, and what the sensors say about themselves.' }),
    (S) => ({ action: 'find_events', conditions: [{ signal: S('FCW_Status'), operator: '=', value: 'Fault' }], signals: [S('Radar_Fail'), S('Cam_Fail')], why: 'When does the FCW report a fault, and which sensor has failed then?' }),
    () => ({ action: 'find_in_code', text: 'FCW_Status Fcw_State_en', why: 'Which function decides on this state?' }),
    () => ({ action: 'read_code', text: 'Fcw_HasFault', why: 'This function says when it is a fault.' }),
    (S) => ({ action: 'check_logic', start_s: 61, match: 'any', checks: [{ place: PLACE, formula: `${S('Radar_Fail')} == 1` }, { place: PLACE, formula: `${S('Cam_Fail')} == 1` }], why: 'Which part of the condition was true?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The software reports the fault too early. Only the front radar has failed from 60 s to 66 s, and the camera works. The code says “or” where the requirement FCW-12 says that both sensors must have failed.',
    causes: [
      { title: 'The fault check has “or” instead of “and”', likelihood: 'high', area: 'software', places: [PLACE], why: 'The comment above the function says that it is only a fault when both sensors have failed. The code already reports one when the radar has failed.', evidence: ['E4', 'E5'] },
      { title: 'The front radar has failed for 6 s', likelihood: 'medium', area: 'vehicle', places: [], why: 'This has started it, but the FCW should go on with the camera.', evidence: ['E2'] },
    ],
    advice: [
      { kind: 'fix', text: 'Use && instead of || in Fcw_HasFault.', why: 'Then the FCW goes on when one of the sensors works.', evidence: ['E4'] },
      { kind: 'test', text: 'Repeat the drive with a covered radar, and then with a covered camera.', why: 'The FCW must not report a fault in either of them.', evidence: [] },
    ],
    domain: 'ADAS', offers: [], open: ['The recording does not say why the radar has failed.'], logic: 'E5',
  },
}
/** A question about a state that three scenarios set, each at its own place */
const WARNS = { text: 'Fcw_State_en', value: 'ASSIST_ACTIVE' }
const WHICH_PLACE = {
  steps: [
    () => ({ action: 'find_signals', text: 'FCW_Status AEB_TTC TurnSignal SteeringWheelAngle VehicleSpeed', why: 'The state of the FCW, and what it can depend on.' }),
    () => ({ action: 'where_set', ...WARNS, why: 'Which places can make the FCW active?' }),
    (S) => {
      const turns = `${S('TurnSignal')} != 0 and abs(${S('SteeringWheelAngle')}) > 90`
      return {
        action: 'who_set', ...WARNS, start_s: 53.7, signals: [S('FCW_Status')], why: 'Which of the three places fits to this moment?',
        checks: [
          { place: 'P1', formula: `${S('AEB_TTC')} < 3` }, { place: 'P2', formula: turns }, { place: 'P2', formula: `${S('AEB_TTC')} < 4` },
          { place: 'P3', formula: `not (${turns})` }, { place: 'P3', formula: `${S('VehicleSpeed')} < 75` }, { place: 'P3', missing: 'PathIsCrossed' },
        ],
      }
    },
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'Three places in the software can make the FCW active. Only one is left for 53.7 s: the scenario in which somebody runs onto the road from the side. Nothing was ahead in the own lane, and the car did not turn. To be sure, record PathIsCrossed, because it has started this warning.',
    causes: [{ title: 'The scenario for somebody from the side has set it', likelihood: 'medium', area: 'design', places: ['Fcw/Fcw.c:49'], why: 'It is the only place that the recording does not rule out. It does not use the time to the object ahead, so that one can be empty.', evidence: ['E2', 'E3'] }],
    advice: [{ kind: 'test', text: 'Record PathIsCrossed with XCP, and repeat the drive.', why: 'The recording does not have this result of the sensor fusion.', evidence: ['E3'] }],
    domain: 'ADAS', offers: [], open: ['Whether somebody was really at the side of the road.'], logic: 'E3',
  },
}
/** The same fault, found without its time */
const ALWAYS = {
  steps: [
    () => ({ action: 'find_signals', text: 'FCW_Status Radar_Fail Cam_Fail', why: 'The state of the FCW, and what the sensors say about themselves.' }),
    () => ({ action: 'read_code', text: 'Fcw_HasFault', why: 'This function says when it is a fault, and its comment has the requirement.' }),
    (S) => ({ action: 'check_rule', text: `${S('FCW_Status')} == 5`, value: 'requirement', checks: [{ place: PLACE, formula: `${S('Radar_Fail')} == 1` }, { place: PLACE, formula: `${S('Cam_Fail')} == 1` }], why: 'Is it only a fault when both sensors have failed, as FCW-12 says?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'Yes, once: from 60 s to 66 s, the FCW reports a fault although only the front radar has failed. The requirement FCW-12 says that both sensors must have failed.',
    causes: [{ title: 'The fault check has “or” instead of “and”', likelihood: 'high', area: 'software', places: [PLACE], why: 'The comment above the function says that the warning works with one of the sensors. The code already reports a fault when one of them has failed.', evidence: ['E2', 'E3'] }],
    advice: [{ kind: 'fix', text: 'Use && instead of || in Fcw_HasFault.', why: 'Then the FCW goes on when one of the sensors works.', evidence: ['E2'] }],
    domain: 'ADAS', offers: [], open: ['Both sensors never failed together in this drive, so this case was not tested.'], logic: 'E3',
  },
}
/** A question about a bus log and a file from inside a control unit, in one window */
const BOTH_FILES = {
  steps: [
    () => ({ action: 'compare_files', why: 'Which signals are in both files, and are they the same?' }),
    () => ({ action: 'find_signals', text: 'AEB decel request status', why: 'What belongs to the request to brake, on the bus and inside?' }),
    (S) => ({ action: 'statistics', signals: [S('AEB_DecelRequest'), S('Aeb_DecelRequest_f32')], start_s: 59, end_s: 63, why: 'How hard does each of them ask the car to brake?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The speed and the states are the same in both files. The request to brake is not: inside the control unit, the AEB asks for -9 m/s² from 59.9 s on, but only -8.5 m/s² is sent on the bus.',
    causes: [
      { title: 'The request is limited before it is sent', likelihood: 'medium', why: 'The value inside is right until then, and the one on the bus stays at -8.5 m/s² the whole time. A limit in the software or in the DBC file would look like this.', evidence: ['E1', 'E3'] },
    ],
    advice: [{ kind: 'test', text: 'Record the variable that is written into the message with XCP too.', why: 'It shows whether the value is changed in the software or when it is sent.', evidence: ['E3'] }],
    offers: [], open: ['Which of both values the requirement asks for.'],
  },
}
/** A question that the knowledge cannot answer, for the list of open questions. */
const UNKNOWN = {
  steps: [{ action: 'search_knowledge', text: 'steering wheel vibration', domain: BRAKES, why: 'Has the team seen this before?' }, { action: 'finish', why: 'The knowledge has nothing about it.' }],
  report: {
    summary: 'The recording does not show why the steering wheel vibrates.',
    causes: [{ title: 'A front wheel is not balanced', likelihood: 'low', why: 'This is a usual cause at this speed.', evidence: [] }], advice: [], offers: [], open: [], domain: BRAKES,
  },
}
const KNOWN = {
  ...UNKNOWN.report, summary: 'The steering wheel probably vibrates because a front tire has a flat spot from the hard stop before.',
  causes: [{ title: 'A front tire has a flat spot', likelihood: 'medium', why: 'The knowledge says that this happens after a hard stop.', evidence: ['E1'] }],
}
/** Compares an answer with the confirmed one, for the tests with standard questions. */
function judge(question) {
  const [confirmed, given] = question.split('Confirmed answer:')[1].split('Summary of the assistant:')
  const words = [['worn', 'grip'], ['flat spot', 'flat spot'], ['road', 'road']].find(([x]) => confirmed.includes(x))
  const cause = given.split('\n').findIndex((x) => /^\d\. /.test(x) && x.includes(words[1]))
  const number = cause < 0 ? 0 : Number(given.split('\n')[cause][0])
  return { cause: number, summary: false, why: number ? `Cause ${number} says the same in other words.` : 'No cause names the confirmed one.' }
}
/** A conversation: a question, and one that only makes sense after it. */
const HARDEST = {
  steps: [
    () => ({ action: 'find_signals', text: 'acceleration brake pressure', why: 'These signals show how hard the car brakes.' }),
    (S) => ({ action: 'statistics', signals: [S('LongAccel'), S('BrakePressure')], why: 'When are both at their limits?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'At 60.4 s. The car slows down with 8.5 m/s² there, and the brake pressure reaches 88 bar at 60.5 s.',
    causes: [], advice: [], offers: [{ kind: 'signals', title: 'The hardest braking', signals: ['LongAccel', 'BrakePressure'], start_s: 58, end_s: 63 }], open: [],
  },
}
const HOW_FAST = {
  steps: [
    () => ({ action: 'find_signals', text: 'vehicle speed', why: 'How fast the car was is not known yet.' }),
    (S) => ({ action: 'statistics', signals: [S('VehicleSpeed')], start_s: 59, end_s: 62, why: 'The speed right before this braking, and until the car stands still.' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The car drove 30 km/h until 59.9 s and stands still at 61.3 s, so it needed 1.4 s.',
    causes: [], advice: [], offers: [], open: [],
  },
}
/** A question about what goes together. The numbers are really calculated. */
const TOGETHER = {
  steps: [
    () => ({ action: 'use_skill', text: 'Find out who brakes the car', why: 'The team has a method for this kind of question.' }),
    () => ({ action: 'find_signals', text: 'acceleration brake', why: 'Which signal shows that the car brakes?' }),
    (S) => ({ action: 'what_goes_with', conditions: [{ signal: S('LongAccel'), operator: '<', value: '-1' }], why: 'What is different in these moments than in the rest of the drive?' }),
    (S) => ({ action: 'usual_values', signals: [S('LongAccel'), S('BrakePressure')], why: 'Is this much for our drives?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The ACC brakes, not the driver. Each of the 4 times, ACC_AccelRequest falls 0.36 s before the car slows down, and BrakePressure rises after it. The object ahead is slower each time. Both signals stay in their usual range.',
    causes: [], advice: [], offers: [], open: [],
  },
}
/** What it proposes to write into the knowledge after the conversation about the wheel that locks */
/** A question about requirements. The results are really calculated. */
const REQUIRED = {
  steps: [
    () => ({ action: 'find_signals', text: 'BrakePressed BrakeLight VehicleSpeed WheelSpeedFL WheelSpeedFR LongAccel HazardLights', why: 'The signals that the requirements are about.' }),
    (S) => ({ action: 'check_requirement', text: 'BRK-12', when: `${S('BrakePressed')} == 1`, must: `${S('BrakeLight')} == 1`, least_s: 0.3, why: 'Does the brake light come on in time, each time?' }),
    (S) => ({ action: 'check_requirement', text: 'BRK-14', when: `${S('VehicleSpeed')} > 15`, must: `${S('WheelSpeedFL')} > 10 and ${S('WheelSpeedFR')} > 10`, why: 'Does a front wheel lock while the car drives?' }),
    () => ({ action: 'check_requirement', text: 'BRK-17', why: 'This recording has no signal with the temperature of the brake discs.' }),
    (S) => ({ action: 'check_requirement', text: 'BRK-21', when: `${S('VehicleSpeed')} > 60 and ${S('LongAccel')} < -7`, must: `${S('HazardLights')} == 1`, least_s: 0.5, why: 'Do the hazard lights come on in an emergency stop?' }),
    () => ({ action: 'finish', why: 'All four requirements are looked at.' }),
  ],
  report: {
    summary: 'One of the four requirements is not met in this recording: BRK-14, because the front left wheel locks at 66.5 s. BRK-12 is met. BRK-17 and BRK-21 cannot be judged with this recording.',
    causes: [], offers: [], open: [], domain: BRAKES,
    advice: [
      { kind: 'test', text: 'Record the temperature of the brake discs.', why: 'BRK-17 cannot be checked without it.', evidence: ['E5'] },
      { kind: 'test', text: 'Brake as hard as possible from more than 60 km/h.', why: 'The situation of BRK-21 was never there.', evidence: ['E6'] },
    ],
  },
}
const DRAFT = {
  title: 'One front wheel locks in a hard stop, because its tire has less grip',
  symptom: 'In a hard stop only the front left wheel locks, two times for 0.2 s at most. WheelSpeedFL falls below 10 km/h, while WheelSpeedFR still has more than 12 km/h.',
  cause: 'The tire at the front left had less grip than the other one. Both wheels got the same BrakePressure, so only this one lost its speed, and the ABS had to let the pressure out.',
  proof: 'Search for WheelSpeedFL < 10 km/h and WheelSpeedFR > 12 km/h: 2 times in this drive, and never in the other drives.\nCompare BrakePressure in these moments: it was the same for both wheels.',
  not_it: '', fix: 'Compare the tread of both front tires, and replace them together. This is a proposal, nobody has done it yet.',
  lesson: 'When only one wheel locks, look at its tire before you look at the brakes.', domain: BRAKES, evidence: ['E4', 'E5', 'E6'],
}
const RULE_DRAFT = {
  title: 'The FCW reports a fault although only one sensor has failed',
  symptom: 'FCW_Status changes to “Fault” at 60 s and stays there for 6 s. Only Radar_Fail is 1 in this time, Cam_Fail is 0.',
  cause: 'The function Fcw_HasFault checks both sensors with “or”. The requirement FCW-12 says that it is only a fault when both have failed, so it has to be “and”.',
  proof: 'Rule and recording: from 60 s to 66 s the condition of the code was true, and the one of the requirement was not.\nRead the code: Fcw/Fcw.c, line 10.',
  not_it: '', fix: 'Use && instead of || in Fcw_HasFault. This is a proposal, nobody has tested it yet.',
  lesson: 'When a function reports a fault too early, compare its condition with the requirement first.', domain: 'ADAS', evidence: ['E2', 'E3'],
}
const RULE_LESSONS = [
  { kind: 'rule', title: 'When the FCW may report a fault', text: 'FCW_Status is only “Fault” when Radar_Fail and Cam_Fail are both 1. With one of the sensors, the warning has to work (FCW-12).', domain: 'ADAS', evidence: ['E3'] },
  { kind: 'term', title: 'Radar_Fail and Cam_Fail', text: 'What the front radar and the front camera say about themselves. 1 means that the sensor has failed.', domain: 'ADAS', evidence: ['E1'] },
]
const LESSONS = [
  { kind: 'rule', title: 'How to find a wheel that locks', text: 'Search for a WheelSpeed signal below 10 km/h while the wheel on the other side has more than 12 km/h. In a turn the difference is smaller, so this finds only wheels that lock.', domain: BRAKES, evidence: ['E4', 'E6'] },
  { kind: 'rule', title: 'Time until the ABS ends the locking of a wheel', text: 'The ABS lets a wheel turn again after 0.2 s at most. If a WheelSpeed signal stays near 0 km/h for longer while the car drives, look at the ABS.', domain: BRAKES, evidence: ['E4'] },
  { kind: 'term', title: 'WheelSpeedFL, FR, RL and RR', text: 'The speeds of the four wheels: front left, front right, rear left and rear right.', domain: BRAKES, evidence: ['E2'] },
]

/** A question with two causes that sound right. Both are really tested. */
const TESTED = {
  steps: [
    () => ({ action: 'find_signals', text: 'ACC_Status Radar_Fail EngineWarningLamp', why: 'The state of the ACC, and what could be the reason.' }),
    (S) => ({ action: 'test_cause', conditions: [{ signal: S('ACC_Status'), operator: '=', value: 'Fault' }], text: `${S('Radar_Fail')} == 1`, why: 'Has the radar failed each time when the ACC reports a fault?' }),
    (S) => ({ action: 'test_cause', conditions: [{ signal: S('ACC_Status'), operator: '=', value: 'Fault' }], text: `${S('EngineWarningLamp')} == 1`, why: 'The engine warning lamp is on in this drive too. Does it have the same reason?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The ACC reports a fault from 60 s to 66 s, because the front radar has failed for the same time. The engine warning lamp has nothing to do with it.',
    causes: [
      { title: 'The front radar has failed', likelihood: 'high', why: 'It fails at the moment when the fault of the ACC begins, works again when it ends, and never fails without it.', evidence: ['E2'], test: 'E2' },
      { title: 'A problem with the engine', likelihood: 'low', why: 'The engine warning lamp was off when the ACC reported the fault.', evidence: ['E3'], test: 'E3' },
    ],
    advice: [{ kind: 'test', text: 'Read the trouble codes of the radar.', why: 'The recording does not say why it has failed.', evidence: [] }],
    domain: 'ADAS', offers: [], open: ['Why the radar has failed for 6 s.'],
  },
}

/** A question that fits to two things. The assistant asks which one is meant, and what only a person knows. */
const UNCLEAR = {
  steps: [
    (S) => ({ action: 'find_signals', text: 'AEB_Status AES_Status LKA_Status LDW_Status Cam_Fail', why: 'The states of the functions, and of the camera that they need.' }),
    () => ({
      action: 'ask_user', why: 'Two things did not work in this drive, and they have different causes.',
      questions: [
        { question: 'The AEB did not brake at 57.4 s, and the lane functions were off from 70 s to 80 s. Which one do you mean?', why: 'Both have another cause, so I would look into other signals.', choices: ['The AEB at 57.4 s', 'The lane functions from 70 s on', 'Both'] },
        { question: 'Was the windshield or the camera replaced before this drive?', why: 'After that, the camera has to be calibrated. The recording cannot show this.', choices: ['Yes', 'No'] },
      ],
    }),
    (S) => ({ action: 'test_cause', conditions: [{ signal: S('LKA_Status'), operator: '=', value: 'Fault' }], text: `${S('Cam_Fail')} == 1`, why: 'Has the camera failed each time when the lane functions report a fault?' }),
    () => ({ action: 'finish', why: 'The results answer the question.' }),
  ],
  report: {
    summary: 'The lane functions were off from 70 s to 80 s, because the front camera has failed for the same time. As you have said, the windshield is the first one of the car, so a missing calibration is not the reason.',
    causes: [{ title: 'The front camera has failed', likelihood: 'high', area: 'vehicle', why: 'It fails when the fault of the LKA begins, and works again when it ends.', evidence: ['E3'], test: 'E3' }],
    advice: [{ kind: 'test', text: 'Read the trouble codes of the camera.', why: 'The recording does not say why it has failed.', evidence: [] }],
    domain: 'ADAS', offers: [], open: ['Whether the camera was wet or dirty.', 'Whether this also happens in other cars of the same model.'],
    assumed: ['The LDW has the same cause as the LKA, because both need the camera.'],
  },
}

/** What the server does by itself comes first: the search in the requirements, and then a look at the obvious places. */
const OF_SERVER = /^E\d+: (what_changed|trouble_codes|bus_findings|check_sensor|What changed|Trouble codes|Bus health|Check a sensor)\b/
const stepsIn = (question) => (question.match(/^E\d+: .*/gm) ?? []).filter((x) => !/^E\d+: (find_requirements|Search the requirements)/.test(x))
function lookedFirst(question) {
  const steps = stepsIn(question), other = steps.findIndex((x) => !OF_SERVER.test(x))
  return other < 0 ? steps.length : other
}
/** The numbers of the steps above are those without the first look, which has 2 or 3 steps. */
const numbered = (report, question) => JSON.parse(JSON.stringify(report).replace(/"E(\d+)"/g, (_, n) => `"E${Number(n) + lookedFirst(question)}"`))

/** `again`: the server has checked the answer and asks for a better one. Those of the pictures are already as they should be. */
function assistant(question, reporting, again) {
  if (again && !reporting) return { action: 'finish', why: 'The recording has nothing else for it.' }
  const said = chosen(question, reporting)
  return reporting ? numbered(said, question) : said
}

/** How many steps the AI has chosen */
const own = (question) => stepsIn(question).length - lookedFirst(question)

function chosen(question, reporting) {
  // After somebody has written a rule about it, the answer is another one.
  if (question.split('\n')[1].includes('vibrate') && question.includes('flat spot')) return reporting ? KNOWN : UNKNOWN.steps[1]
  if (question.split('\n')[1].includes('vibrate')) return reporting ? UNKNOWN.report : UNKNOWN.steps[own(question)]
  const S = (name) => question.match(new RegExp(`\\b(S\\d+)[ |]${name}\\b`))?.[1] ?? name
  if (question.split('\n')[1].includes('hardest') || question.includes('The conversation so far:')) {
    const { report, steps } = question.includes('The conversation so far:') ? HOW_FAST : HARDEST
    const now = own(question.split('That was before.').at(-1))
    return reporting ? { ...report, offers: report.offers.map((x) => ({ ...x, signals: x.signals.map(S) })) } : steps[now](S)
  }
  if (question.split('\n')[1].includes('assistance not work')) return reporting ? UNCLEAR.report : UNCLEAR.steps[own(question)](S)
  if (question.split('\n')[1].includes('whenever')) return reporting ? TOGETHER.report : TOGETHER.steps[own(question)](S)
  if (question.split('\n')[1].includes('BRK-')) return reporting ? REQUIRED.report : REQUIRED.steps[own(question)](S)
  if (question.split('\n')[1].includes('both files')) return reporting ? BOTH_FILES.report : BOTH_FILES.steps[own(question)](S)
  if (question.split('\n')[1].includes('Which place')) return reporting ? WHICH_PLACE.report : WHICH_PLACE.steps[own(question)](S)
  if (question.split('\n')[1].includes('ever report')) return reporting ? ALWAYS.report : ALWAYS.steps[own(question)](S)
  if (question.split('\n')[1].includes('ACC report')) return reporting ? TESTED.report : TESTED.steps[own(question)](S)
  if (question.split('\n')[1].includes('FCW')) return reporting ? IN_CODE.report : IN_CODE.steps[own(question)](S)
  if (reporting) return REPORT(S)
  return STEPS[own(question)](S)
}

/** Words in an entry of the knowledge → its domain. The first one that fits. The title counts more than the text */
const DOMAINS = [[/FCW|radar|camera/i, 'ADAS'], [/brake|wheel|tire/i, BRAKES], [/battery|voltage/i, 'Battery and charging']]
const sorted = (question) => ({
  entries: question.split('\n\n').filter((x) => /^K\d+: /.test(x)).map((x) => ({ entry: x.split(':')[0], domain: [x.split('\n')[0], x].map((text) => DOMAINS.find(([words]) => words.test(text))?.[1]).find(Boolean) ?? 'General' })),
})

/** Only the two rules of the picture about contradictions do not fit together. */
const compared = (question) => {
  const other = question.match(/^(K\d+): rule “Supply voltage”/m)
  return { pairs: other && question.includes('must stay above 9 V') ? [{ entry: other[1], verdict: 'unclear', new_says: 'BatteryVoltage must stay above 9 V.', entry_says: 'BatteryVoltage must stay between 11.5 V and 15 V while the engine runs.', why: 'One limit is 9 V and the other one is 11.5 V. The new rule does not say when it counts.' }] : [] }
}

/** What is wrong according to BRAKE-152 of backend/tests/fake_jira.py */
const ISSUES = [
  ['The front left wheel locks in a hard stop from about 70 km/h'],
  ['BrakePressure rises about 0.3 s after the pedal'],
  ['The brake pedal vibrates below 20 km/h'],
  ['The brake lamp stays on for 2 s after the pedal is released', true],
].map(([title, solved = false]) => ({ ticket: 'BRAKE-152', title, solved }))

/** What it finds in the invented tickets of setup.mjs */
const TICKET_CASES = {
  radar: {
    tickets: ['T1', 'T2'], cause_says: 'The heater of the radome was off because the outside temperature was not known yet', fix_says: 'Software 3.4 heats when the temperature is not known',
    title: 'Radar blind after a cold start: heater of the radome off', symptom: 'FrntRdr_Blind is 1 for about 40 s after a start below -10 °C. The ACC is not available for this time.',
    cause: 'The heater of the radome was off, because the outside temperature was not known yet.', proof: 'Start at -15 °C and look at FrntRdr_Blind. With software 3.4, it stayed 0.',
    not_it: '', fix: 'Software 3.4: it heats when the temperature is not known.', lesson: '', domain: 'ADAS',
  },
  abs: {
    tickets: ['T1'], cause_says: 'The gap of the wheel speed sensor at the front left was too large', fix_says: '',
    title: 'ABS lamp while parking: gap of the wheel speed sensor too large', symptom: 'The ABS lamp comes on at walking pace with full steering lock. WheelSpeedFL drops to 0 for 200 ms each time, and C0035 is set.',
    cause: 'The gap of the wheel speed sensor at the front left was too large.', proof: '', not_it: '', fix: '', lesson: '', domain: BRAKES,
  },
}

function answer(question, instructions) {
  if (instructions.includes('`cause_says`')) return TICKET_CASES[question.includes('Radar') ? 'radar' : 'abs']
  if (instructions.includes('List the separate')) return { issues: ISSUES }
  if (instructions.includes('to which domain it')) return sorted(question)
  if (instructions.includes('`new_says`')) return compared(question)
  if (instructions.startsWith('You compare the answer')) return judge(question)
  if (instructions.includes('Write the case.')) return numbered(question.includes('ever report') ? { ...RULE_DRAFT, more: RULE_LESSONS } : { ...DRAFT, more: LESSONS }, question)
  if (instructions.includes('Say what is worth keeping.')) return numbered({ more: LESSONS }, question)
  if (question.startsWith('Question of the user:')) return assistant(question, question.includes('Now write the report'), question.includes('You have written an answer already'))
  const list = (question.split('Signals of the recording:')[1] ?? '').split('\n')
  if (question.startsWith('The user looks for:')) {
    const text = question.split('\n')[1]
    const known = DESCRIBED.find(([words]) => words.test(text))?.[1] ?? []
    return { found: known.flatMap(([name, why]) => { const x = lineOf(list, name); return x ? [{ ...x, n: '', why }] : [] }) }
  }
  if (question.startsWith('Inputs:')) {
    return { found: Object.entries(INPUTS).flatMap(([input, name]) => { const x = question.includes(`\n${input}:`) && lineOf(list, name); return x ? [{ input, ...x }] : [] }) }
  }
  if (question.startsWith('Wanted signals:')) {
    const wanted = question.split('\n\n')[0].split('\n').slice(2).map((x) => x.split('|'))
    return { answers: wanted.map(([number, name]) => {
      const x = SAME[name] && lineOf(list, SAME[name][0])
      return { wanted: Number(number), found: x ? [{ ...x, n: '', why: SAME[name][1] }] : [] }
    }) }
  }
  return {}
}

export function startAi(port) {
  return createServer(async (request, response) => {
    let body = ''
    for await (const part of request) body += part
    const [{ content: instructions }, { content: question }] = JSON.parse(body).messages
    const content = JSON.stringify(answer(question, instructions))
    response.setHeader('Content-Type', 'application/json')
    response.end(JSON.stringify({ choices: [{ message: { content }, finish_reason: 'stop' }], usage: { prompt_tokens: Math.round(question.length / 3), completion_tokens: Math.round(content.length / 3) } }))
  }).listen(port, 'localhost')
}
