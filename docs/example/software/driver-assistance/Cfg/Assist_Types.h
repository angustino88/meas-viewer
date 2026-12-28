/* Invented software of a control unit for driver assistance. It fits to the sample drives in docs/example. */
#ifndef ASSIST_TYPES_H
#define ASSIST_TYPES_H

#include "Std_Types.h"

/* States of every function, as they are sent on the bus */
typedef enum
{
  ASSIST_OFF = 0,
  ASSIST_STANDBY,
  ASSIST_ACTIVE,
  ASSIST_DRIVER_OVERRIDE,
  ASSIST_NOT_AVAILABLE,
  ASSIST_FAULT
} Assist_StateType;

typedef enum
{
  FCW_NO_WARNING = 0,
  FCW_EARLY_WARNING,
  FCW_ACUTE_WARNING
} Fcw_LevelType;

/* What the sensors say about themselves */
typedef struct
{
  boolean RadarFailed;
  boolean CameraFailed;
  boolean RadarBlind;
} Assist_SensorsType;

typedef enum
{
  TURN_OFF = 0,
  TURN_LEFT,
  TURN_RIGHT
} Assist_TurnType;

/* What the driver does */
typedef struct
{
  Assist_TurnType TurnSignal;
  float32 SteeringAngle; /* deg, without its sign */
  float32 Speed;         /* km/h */
} Assist_TripType;

#endif
