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

/** What the assistant does in its picture, step by step. The results are real: the tool calculates them. */
const STEPS = [
  () => ({ action: 'search_knowledge', text: 'wheel locks ABS slip braking', why: 'Has the team seen this before, and how much slip is allowed?' }),
  () => ({ action: 'find_signals', text: 'wheel speed', why: 'The speeds of all wheels show which one locks.' }),
  () => ({ action: 'find_signals', text: 'brake pressure', why: 'The pressure shows how hard the car brakes.' }),
  (S) => ({
    action: 'find_events', why: 'When is the front left wheel much slower than the front right one?',
    conditions: [{ signal: S('WheelSpeedFL'), operator: '<', value: '10' }, { signal: S('WheelSpeedFR'), operator: '>', value: '12' }], signals: [S('BrakePressure'), S('WheelSpeedRL')],
  }),
  (S) => ({ action: 'statistics', signals: [S('BrakePressure'), S('BrakePedalPressure')], start_s: 65, end_s: 69, why: 'Is it the pressure of the driver alone?' }),
  (S) => ({
    action: 'other_recordings', why: 'Does it also happen on other drives with this car?',
    conditions: [{ signal: S('WheelSpeedFL'), operator: '<', value: '10' }, { signal: S('WheelSpeedFR'), operator: '>', value: '12' }],
  }),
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
  open: ['The recording has no signal for the state of the road.'],
})
/** A question that the knowledge cannot answer, for the list of open questions. */
const UNKNOWN = {
  steps: [{ action: 'search_knowledge', text: 'steering wheel vibration', why: 'Has the team seen this before?' }, { action: 'finish', why: 'The knowledge has nothing about it.' }],
  report: {
    summary: 'The recording does not show why the steering wheel vibrates.',
    causes: [{ title: 'A front wheel is not balanced', likelihood: 'low', why: 'This is a usual cause at this speed.', evidence: [] }], advice: [], offers: [], open: [],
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
function assistant(question, reporting) {
  // After somebody has written a rule about it, the answer is another one.
  if (question.split('\n')[1].includes('vibrate') && question.includes('flat spot')) return reporting ? KNOWN : UNKNOWN.steps[1]
  if (question.split('\n')[1].includes('vibrate')) return reporting ? UNKNOWN.report : UNKNOWN.steps[question.match(/^E\d+: /gm)?.length ?? 0]
  const known = question.match(/^Signals so far: (.*)$/m)?.[1] ?? ''
  const S = (name) => known.match(new RegExp(`(S\\d+) ${name}\\b`))?.[1] ?? name
  if (reporting) return REPORT(S)
  return STEPS[question.match(/^E\d+: /gm)?.length ?? 0](S)
}

function answer(question, instructions) {
  if (instructions.startsWith('You compare the answer')) return judge(question)
  if (question.startsWith('Question of the user:')) return assistant(question, instructions.includes('Now write the report'))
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
