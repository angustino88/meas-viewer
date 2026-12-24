/**
 * What sensors can tell about the things around the car, with the names in the mapping file. The kinds and values are those of
 * backend/app/processing/vocabulary.py.
 *
 * The names are those of ASAM OSI 3.7.0, message SensorData, where OSI has one. Those of `own` groups, and the values marked with
 * `own`, are not from OSI.
 */
export interface Input { name: string; label: string; text: string; more?: true } // more: not needed for the picture
export interface Kind { word: string; own?: true; title: string; how: 'numbered' | 'sides' | 'single' | 'named'; values: Record<string, Input> }

const FOUND = {
  valid: { name: 'valid', label: 'Is there', text: 'Whether there is one: 0 is none. Values: 0=invalid. Not from OSI' },
  id: { name: 'header.tracking_id', label: 'ID', text: 'ID. If one of them means that there is nothing, Values: 0=invalid' },
  existence: { name: 'header.existence_probability', label: 'Existence', text: 'How sure the sensor is that it exists, 0 to 1 or in %. 0 is none' },
} satisfies Record<string, Input>
const place = (base: string, what: string) => ({
  distance_x: { name: `${base}.position.x`, label: 'Distance ahead', text: 'Distance ahead of the sensor' },
  distance_y: { name: `${base}.position.y`, label: 'Distance to the side', text: 'Distance to the side' },
  distance_z: { name: `${base}.position.z`, label: 'Height above sensor', text: `Height of the middle of the ${what} above the sensor` },
}) satisfies Record<string, Input>
const own = (name: string, label: string, text: string): Input => ({ name, label, text: `${text}. Not from OSI`, more: true })

export const SIDES = {
  left: 'Left', right: 'Right', next_left: 'Next one on the left', next_right: 'Next one on the right', road_edge_left: 'Edge of the road on the left', road_edge_right: 'Edge of the road on the right',
}
export type Side = keyof typeof SIDES

export const KINDS = {
  object: {
    word: 'moving_object', title: 'Other road users', how: 'numbered',
    values: {
      ...place('base', 'object'),
      speed_x: { name: 'base.velocity.x', label: 'Speed ahead', text: 'Speed in the same direction as the distance ahead' },
      speed_y: { name: 'base.velocity.y', label: 'Speed to the side', text: 'Speed to the side' },
      type: { name: 'candidate.type', label: 'Type', text: 'Type. Values: 1=car|2=truck|3=motorcycle|4=bicycle|5=pedestrian' },
      ...FOUND,
      id: { ...FOUND.id, text: `${FOUND.id.text}. Needed when all objects are sent in the same message, one after the other: then leave out {n} everywhere, as in moving_object.base.position.x` },
      length: { name: 'base.dimension.length', label: 'Length', text: 'Length of the object' },
      width: { name: 'base.dimension.width', label: 'Width', text: 'Width of the object' },
      height: { name: 'base.dimension.height', label: 'Height', text: 'Height of the object. Without it, a usual one for the type is drawn in 3D' },
      heading: { name: 'base.orientation.yaw', label: 'Direction', text: 'Direction of the object. 0 is where the sensor looks' },
      point: { name: 'reference_point', label: 'Reference point', text: 'The point of the object to which the distances are measured. Values: 0=rear|1=rear left|2=left|3=front left|4=front|5=front right|6=right|7=rear right|8=center. Check the numbers of your sensor' },
      state: { name: 'header.measurement_state', label: 'Measured', text: 'Measured now, or only predicted. Values: 0=measured|1=predicted. Check the numbers of your sensor' },
      movement: { name: 'movement_state', label: 'Movement', text: 'Moving, stopped or stationary. Values: 2=moving|3=stopped|4=stationary', more: true },
      direction: own('movement_direction', 'Its way', 'The same way as the own car, towards it, or crossing. Values: 1=oncoming|2=same|3=crossing'),
      acceleration_x: { name: 'base.acceleration.x', label: 'Acceleration ahead', text: 'Acceleration ahead', more: true },
      acceleration_y: { name: 'base.acceleration.y', label: 'Acceleration to the side', text: 'Acceleration to the side', more: true },
      yaw_rate: { name: 'base.orientation_rate.yaw', label: 'Yaw rate', text: 'How fast the object turns', more: true },
      confidence: { name: 'candidate.probability', label: 'Type is right', text: 'How sure the sensor is about the type, 0 to 1 or in %', more: true },
      obstacle: own('obstacle_probability', 'Is an obstacle', 'How sure the sensor is that the car cannot drive over it, 0 to 1 or in %'),
      age: { name: 'header.age', label: 'Age', text: 'How long the object is known. For a number of cycles, write how long one is in the column "factor", such as 0.05, and s as the unit', more: true },
      rcs: { name: 'radar_specifics.rcs', label: 'RCS', text: 'Radar cross section, in dBsm', more: true },
      ttc: own('time_to_collision', 'TTC', 'Time to collision'),
      ttm: own('time_to_maneuver', 'TTM', 'The second time that some functions send, TTM'),
      zone: own('target_zone', 'Zone', 'The zone of a function in which the target is, such as the blind spot'),
      lane: own('assigned_lane', 'Lane', 'The lane in which the object drives'),
      occlusion: own('occlusion', 'Hidden', 'How much of it is hidden'),
      selected: own('selected', 'Is selected', 'Whether a function has chosen this object, such as the car that the own one follows'),
      distance_x_error: { name: 'base_rmse.position.x', label: '± Distance ahead', text: 'Standard deviation of the distance ahead', more: true },
      distance_y_error: { name: 'base_rmse.position.y', label: '± Distance to the side', text: 'Standard deviation of the distance to the side', more: true },
      speed_x_error: { name: 'base_rmse.velocity.x', label: '± Speed ahead', text: 'Standard deviation of the speed ahead', more: true },
      speed_y_error: { name: 'base_rmse.velocity.y', label: '± Speed to the side', text: 'Standard deviation of the speed to the side', more: true },
      acceleration_x_error: { name: 'base_rmse.acceleration.x', label: '± Acceleration ahead', text: 'Standard deviation of the acceleration ahead', more: true },
      acceleration_y_error: { name: 'base_rmse.acceleration.y', label: '± Acceleration to the side', text: 'Standard deviation of the acceleration to the side', more: true },
    },
  },
  lane: {
    word: 'lane', own: true, title: 'Lane lines and road edges', how: 'sides',
    values: {
      offset: { name: 'offset', label: 'Distance (c0)', text: 'Distance to the line at the camera' },
      angle: { name: 'angle', label: 'Angle', text: 'Angle to the line. If the signal is c1, use c1' },
      curvature: { name: 'curvature', label: 'Curvature', text: 'Curvature. If the signal is c2, use c2: it is half of the curvature' },
      curvature_change: { name: 'curvature_change', label: 'Change of it', text: 'Change of the curvature. If the signal is c3, use c3: it is a sixth of it' },
      c0: { name: 'c0', label: 'c0', text: 'The line as y = c0 + c1 x + c2 x² + c3 x³, instead of the four above' },
      c1: { name: 'c1', label: 'c1', text: 'c1 of it' },
      c2: { name: 'c2', label: 'c2', text: 'c2 of it' },
      c3: { name: 'c3', label: 'c3', text: 'c3 of it' },
      range: { name: 'range', label: 'Seen up to', text: 'How far the line is seen' },
      range_start: { name: 'range_start', label: 'Seen from', text: 'Where the seen part of the line begins' },
      valid: { name: 'valid', label: 'Is there', text: 'Whether there is a line. Values: 0=invalid' },
      type: { name: 'type', label: 'Type', text: 'Type of a line. Values: 1=solid|2=dashed. Of an edge of the road: 1=curb|2=guard rail|3=grass' },
      color: { name: 'color', label: 'Color', text: 'Color. Values: 1=white|2=yellow', more: true },
      confidence: { name: 'confidence', label: 'Confidence', text: 'How sure the camera is, 0 to 1 or in %', more: true },
      quality: { name: 'quality', label: 'Quality', text: 'Quality as a state', more: true },
      marking_width: { name: 'marking_width', label: 'Width of the line', text: 'Width of the painted line', more: true },
      lane_width: { name: 'lane_width', label: 'Width of the lane', text: 'Width of the lane', more: true },
      crossing: { name: 'crossing', label: 'Is crossed', text: 'Whether the car drives over the line', more: true },
      departure: { name: 'departure_side', label: 'Leaves to', text: 'The side to which the car leaves the lane', more: true },
      tlc: { name: 'time_to_line_crossing', label: 'TLC', text: 'Time until the car crosses the line', more: true },
      id: { name: 'id', label: 'ID', text: 'ID of the line', more: true },
    },
  },
  sign: {
    word: 'traffic_sign', title: 'Traffic signs', how: 'numbered',
    values: {
      ...place('main_sign.base', 'sign'),
      type: { name: 'main_sign.candidate.classification.type', label: 'Type', text: 'Type. Values: 1=speed limit|2=end of speed limit|3=stop|4=give way|5=no overtaking|6=no entry|7=warning. Others are shown with their text' },
      value: { name: 'main_sign.candidate.classification.value.value', label: 'Value', text: 'Value, such as the speed. For classes, Values: 1=30|2=50' },
      ...FOUND,
      unit: { name: 'main_sign.candidate.classification.value.value_unit', label: 'Unit', text: 'Unit of the value. Values: 1=km/h|2=mph', more: true },
      width: { name: 'main_sign.base.dimension.width', label: 'Width', text: 'Width of the sign', more: true },
      height: { name: 'main_sign.base.dimension.height', label: 'Height', text: 'Height of the sign itself. How high it hangs is position.z', more: true },
      confidence: { name: 'main_sign.candidate.probability', label: 'Confidence', text: 'How sure the camera is about the type, 0 to 1 or in %', more: true },
      more: { name: 'supplementary_sign.candidate.classification.type', label: 'Sign below', text: 'The small sign below it', more: true },
      lane: { name: 'main_sign.candidate.classification.assigned_lane_id', label: 'For the lane', text: 'The lane for which it is', more: true },
      country: { name: 'main_sign.candidate.classification.country', label: 'Country', text: 'Country', more: true },
      passed: own('passed', 'Is passed', 'Whether the car is already behind the sign'),
    },
  },
  light: {
    word: 'traffic_light', title: 'Traffic lights', how: 'numbered',
    values: {
      ...place('base', 'light'),
      color: { name: 'candidate.classification.color', label: 'Color', text: 'The lamp that is on. Values: 0=off|1=red|2=yellow|3=green|4=red yellow. Check the numbers of your sensor' },
      ...FOUND,
      flashing: { name: 'candidate.classification.mode', label: 'Flashes', text: 'Whether it flashes. Values: 0=constant|1=flashing', more: true },
      arrow: { name: 'candidate.classification.icon', label: 'Arrow', text: 'The arrow or picture in the lamp. Values: 1=left|2=straight on|3=right', more: true },
      type: own('type', 'Type', 'Type, such as for cars or for pedestrians'),
      height: { name: 'base.dimension.height', label: 'Height', text: 'Height of the light itself. How high it hangs is position.z', more: true },
      confidence: { name: 'candidate.probability', label: 'Confidence', text: 'How sure the camera is, 0 to 1 or in %', more: true },
      lane: { name: 'candidate.classification.assigned_lane_id', label: 'For the lane', text: 'The lane for which it is', more: true },
      relevant: own('relevant', 'Is for the car', 'Whether it is the one for the own car'),
    },
  },
  point: {
    word: 'free_space', own: true, title: 'Free space', how: 'numbered',
    values: {
      x: { name: 'x', label: 'Point ahead', text: 'Edge of the free space as points, in the order of their numbers: distance ahead of the sensor' },
      y: { name: 'y', label: 'Point to the side', text: 'Distance to the side of the same point' },
    },
  },
  space: {
    word: 'free_space', own: true, title: 'Free space', how: 'single',
    values: {
      valid: { name: 'valid', label: 'Is there', text: 'Whether the free space is known. Values: 0=invalid' },
      confidence: { name: 'confidence', label: 'Confidence', text: 'How sure the camera is, 0 to 1 or in %', more: true },
    },
  },
  limit: {
    word: 'speed_limit', own: true, title: 'Speed limit', how: 'single',
    values: {
      value: { name: 'value', label: 'Speed limit', text: 'The speed limit for the car now, which is not the same as a sign that is seen. In km/h, if the signal has no unit. For classes, Values: 1=30|2=50' },
      valid: { name: 'valid', label: 'Is there', text: 'Whether it is known. Values: 0=invalid' },
      source: { name: 'source', label: 'Comes from', text: 'Values: 1=camera|2=map', more: true },
      confidence: { name: 'confidence', label: 'Confidence', text: '0 to 1 or in %', more: true },
    },
  },
  road: {
    word: 'road', own: true, title: 'Road', how: 'single',
    values: {
      width: { name: 'width', label: 'Width', text: 'Width of the road', more: true },
      curvature: { name: 'curvature', label: 'Curvature', text: 'Curvature of the road', more: true },
      heading: { name: 'heading', label: 'Direction', text: 'Direction of the road, from where the sensor looks', more: true },
    },
  },
  health: {
    word: 'health', own: true, title: 'State of the sensor', how: 'single',
    values: {
      status: { name: 'status', label: 'State', text: 'State of the sensor. Values: 0=init|1=ok|2=reduced' },
      blind: { name: 'blind', label: 'Blind', text: 'Whether it is blind, for example because of dirt or snow. Values: 1=blind' },
      failed: { name: 'failed', label: 'Failed', text: 'Whether it has failed. Values: 1=fault' },
      hot: { name: 'too_hot', label: 'Too hot', text: 'Whether it is too hot. Values: 1=too hot' },
      misaligned: { name: 'misaligned', label: 'Misaligned', text: 'Whether it looks too far to the side. Values: 1=out of range' },
      misaligned_up: { name: 'misaligned_up', label: 'Misaligned upwards', text: 'Whether it looks too far up or down. Values: 1=out of range', more: true },
      yaw: { name: 'measured_yaw', label: 'Turned by', text: 'How far it is turned to the side from where it should look', more: true },
      pitch: { name: 'measured_pitch', label: 'Tilted by', text: 'How far it is tilted up or down', more: true },
      starting: { name: 'starting', label: 'Starting', text: 'Whether it is not ready yet. Values: 1=init', more: true },
      count: { name: 'object_count', label: 'Number of objects', text: 'How many objects it says that it sends. It is compared with those that arrive', more: true },
      dropped: { name: 'object_list_full', label: 'List is full', text: 'Whether it sees more objects than it can send', more: true },
      objects: { name: 'objects_status', label: 'State of the objects', text: 'State of its list of objects', more: true },
      lanes: { name: 'lanes_status', label: 'State of the lanes', text: 'State of its lane lines', more: true },
    },
  },
  function: { // of the car, not of a sensor
    word: 'vehicle_automated_driving_function', title: 'Functions of the car', how: 'named',
    values: {
      state: { name: 'state', label: 'State', text: 'What it does now. Values: 0=off|1=unavailable|2=standby|3=active|4=override|5=fault. Check the numbers of your car' },
      warning: { name: 'warning', label: 'Warning', text: 'Whether it warns. Values: 0=no warning|1=warning|2=strong warning. One signal for both sides has 1=warning left|2=warning right' },
      warning_left: { name: 'warning_left', label: 'Warning left', text: 'Whether it warns of something on the left. Values: 0=no warning|1=warning|2=strong warning' },
      warning_right: { name: 'warning_right', label: 'Warning right', text: 'Whether it warns of something on the right. Values: 0=no warning|1=warning|2=strong warning' },
      active: { name: 'active', label: 'Is active', text: 'Whether it controls the car now, if there is a signal only for that. Values: 1=yes' },
      acceleration: { name: 'requested_acceleration', label: 'Wanted acceleration', text: 'The acceleration or the braking that it asks for' },
      set_speed: { name: 'set_speed', label: 'Set speed', text: 'The speed that the driver has set. In km/h, if the signal has no unit' },
      time_gap: { name: 'time_gap', label: 'Set time gap', text: 'The distance that the driver has set to the car ahead, in s or as a level' },
      distance: { name: 'target_distance', label: 'Distance to target', text: 'Distance to the car ahead that it follows' },
      ttc: { name: 'time_to_collision', label: 'TTC', text: 'Time to collision' },
      override: { name: 'driver_override.active', label: 'Driver overrides', text: 'Whether the driver overrides it, for example with the accelerator. Values: 1=yes' },
      enabled: { name: 'enabled', label: 'Is switched on', text: 'Whether the driver has switched it on. Values: 0=no|1=yes', more: true },
      failed: { name: 'failed', label: 'Has a fault', text: 'Whether it has a fault. Values: 1=yes', more: true },
    },
  },
} satisfies Record<string, Kind>

export type KindName = keyof typeof KINDS
export const KIND_NAMES = Object.keys(KINDS) as KindName[]
/** What a sensor sees, and how it is. */
export const SENSOR_KINDS = KIND_NAMES.filter((x) => x !== 'function')

const WARNS = 'state enabled failed warning'
const BOTH_SIDES = `${WARNS} warning_left warning_right`
/** The functions, in the order in which they are listed, with those values that they have. The names are those of OSI, except the `own` ones. */
export const FUNCTIONS = {
  acc: { word: 'adaptive_cruise_control', short: 'ACC', title: 'Adaptive cruise control', values: 'state active enabled failed override warning set_speed time_gap distance acceleration' },
  fcw: { word: 'forward_collision_warning', short: 'FCW', title: 'Forward collision warning', values: `${WARNS} ttc` },
  aeb: { word: 'automatic_emergency_braking', short: 'AEB', title: 'Automatic emergency braking', values: `${WARNS} active override acceleration ttc` },
  eba: { word: 'emergency_brake_assist', own: true, short: 'EBA', title: 'Emergency brake assist, which helps a driver who brakes', values: 'state active failed acceleration' },
  aes: { word: 'automatic_emergency_steering', short: 'AES', title: 'Automatic emergency steering', values: 'state active failed' },
  ldw: { word: 'lane_departure_warning', short: 'LDW', title: 'Lane departure warning', values: BOTH_SIDES },
  lka: { word: 'lane_keeping_assist', short: 'LKA', title: 'Lane keeping assist', values: `${BOTH_SIDES} active override` },
  bsw: { word: 'blind_spot_warning', short: 'BSW', title: 'Blind spot warning', values: BOTH_SIDES },
  lca: { word: 'lane_change_assist', own: true, short: 'LCA', title: 'Lane change assist, for cars that come closer from behind', values: BOTH_SIDES },
  rcta: { word: 'rear_cross_traffic_warning', short: 'RCTA', title: 'Rear cross traffic alert', values: BOTH_SIDES },
  rcw: { word: 'rear_collision_warning', own: true, short: 'RCW', title: 'Rear collision warning', values: WARNS },
  rear_aeb: { word: 'reverse_automatic_emergency_braking', short: 'Rear AEB', title: 'Automatic emergency braking while driving backwards', values: 'state active enabled failed acceleration' },
  dow: { word: 'door_open_warning', own: true, short: 'DOW', title: 'Door open warning', values: BOTH_SIDES },
  pdc: { word: 'parking_collision_warning', short: 'PDC', title: 'Parking collision warning', values: WARNS },
} satisfies Record<string, { word: string; own?: true; short: string; title: string; values: string }>
export type FunctionName = keyof typeof FUNCTIONS
export const FUNCTION_NAMES = Object.keys(FUNCTIONS) as FunctionName[]

/** The values of a kind. Not every function has all of them. */
export function valuesOf(kind: KindName, n = ''): Record<string, Input> {
  const all: Record<string, Input> = KINDS[kind].values
  if (kind !== 'function' || !Object.hasOwn(FUNCTIONS, n)) return all
  const own = FUNCTIONS[n as FunctionName].values.split(' ')
  return Object.fromEntries(Object.entries(all).filter(([value]) => own.includes(value)))
}
