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

function answer(question) {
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
    const question = JSON.parse(body).messages[1].content
    const content = JSON.stringify(answer(question))
    response.setHeader('Content-Type', 'application/json')
    response.end(JSON.stringify({ choices: [{ message: { content }, finish_reason: 'stop' }], usage: { prompt_tokens: Math.round(question.length / 3), completion_tokens: Math.round(content.length / 3) } }))
  }).listen(port, 'localhost')
}
