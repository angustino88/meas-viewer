import { expect, it } from 'vitest'
import { tabNames } from './tabNames'

const runs = (n: number, name = (i: string) => `2026-12-22_ProjectX_BrakeTest_Run_${i}.blf`) => Array.from({ length: n }, (_, i) => name(String(i + 1).padStart(2, '0')))

it('leaves out what the names share, and keeps the word before a number', () => {
  expect(tabNames(runs(10))).toEqual(Array.from({ length: 10 }, (_, i) => `…Run_${String(i + 1).padStart(2, '0')}`))
  expect(tabNames(runs(3, (i) => `ProjectXBrakeTestDryRoadRun${i}.mf4`))).toEqual(['…Run01', '…Run02', '…Run03'])
})

it('does not cut inside of a number or a word', () => {
  expect(tabNames(['ProjectX_BrakeTest_Speed_100.blf', 'ProjectX_BrakeTest_Speed_120.blf'])).toEqual(['…Speed_100', '…Speed_120'])
  expect(tabNames(['ProjectX_BrakeTest_Wetroad.blf', 'ProjectX_BrakeTest_Wetter.blf'])).toEqual(['…Wetroad', '…Wetter'])
})

it('leaves out the same end too', () => {
  expect(tabNames(['2026-12-22_08-15-03_ProjectX_BrakeTest.blf', '2026-12-22_09-40-51_ProjectX_BrakeTest.blf'])).toEqual(['…08-15-03…', '…09-40-51…'])
  expect(tabNames(['A1_ProjectX_BrakeTest_DryRoad.blf', 'B2_ProjectX_BrakeTest_DryRoad.blf'])).toEqual(['A1…', 'B2…'])
})

it('shows other files with their whole name', () => {
  expect(tabNames(['city.blf', ...runs(4)])).toEqual(['city.blf', '…Run_01', '…Run_02', '…Run_03', '…Run_04'])
  const two = ['ProjectX_BrakeTest_Winter_Run_01.blf', 'ProjectX_BrakeTest_Winter_Run_02.blf', 'ProjectX_BrakeTest_Summer_Run_01.blf', 'ProjectX_BrakeTest_Summer_Run_02.blf']
  expect(tabNames(two)).toEqual(['…Winter_Run_01', '…Winter_Run_02', '…Summer_Run_01', '…Summer_Run_02'])
})

it('changes nothing when the names are short, alone or have nothing in common', () => {
  for (const names of [[], ['city.blf', 'motorway.blf'], ['run_01.blf', 'run_02.blf'], runs(1), ['a_very_long_name_of_a_recording.blf', 'something_else_entirely_different.mf4']]) expect(tabNames(names)).toEqual(names)
})

it('never makes two different names the same', () => {
  const same = [...runs(2), runs(1)[0]!] // in two workspaces
  expect(tabNames(same)).toEqual(['…Run_01', '…Run_02', '…Run_01'])
  expect(tabNames(['ProjectX_BrakeTest_Run_01.blf', 'ProjectX_BrakeTest_Run_01.mf4'])).toEqual(['ProjectX_BrakeTest_Run_01.blf', 'ProjectX_BrakeTest_Run_01.mf4'])
  const hard = ['ProjectX_BrakeTest_Run.blf', 'ProjectX_BrakeTest_Run_Run.blf', 'ProjectX_BrakeTest_Run_2.blf', 'ProjectX_BrakeTest.blf', 'ProjectX_BrakeTest_Run_2_.blf']
  expect(new Set(tabNames(hard)).size).toBe(hard.length)
  const almost = ['Drive_Run_2_ProjectX_BrakeTest.blf', 'Drive_Run_2__ProjectX_BrakeTest.blf']
  expect(new Set(tabNames(almost)).size).toBe(2)
  expect(tabNames(['Prüfstand_Müller_Übungsplatz_1.blf', 'Prüfstand_Müller_Übungsplatz_2.blf'])).toEqual(['…Übungsplatz_1', '…Übungsplatz_2'])
})
