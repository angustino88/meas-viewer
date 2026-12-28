#include "Fcw.h"
#include "Assist_Cfg.h"

static Assist_StateType Fcw_State_en = ASSIST_STANDBY;
static Fcw_LevelType Fcw_Level_en = FCW_NO_WARNING;

/* Req FCW-12: the warning works with the radar or with the camera. It is only a fault when both have failed. */
static boolean Fcw_HasFault(const Assist_SensorsType *Sensors)
{
  return (boolean)(Sensors->RadarFailed || Sensors->CameraFailed);
}

static Fcw_LevelType Fcw_LevelOf(float32 Ttc)
{
  if (Ttc < FCW_TTC_ACUTE)
  {
    return FCW_ACUTE_WARNING;
  }
  return (Ttc < FCW_TTC_EARLY) ? FCW_EARLY_WARNING : FCW_NO_WARNING;
}

/* Scenario 1: something in the own lane, such as the end of a traffic jam */
static void Fcw_CheckAhead(float32 Ttc)
{
  const Fcw_LevelType Level = Fcw_LevelOf(Ttc);

  if (Level != FCW_NO_WARNING)
  {
    Fcw_Level_en = Level;
    Fcw_State_en = ASSIST_ACTIVE;
  }
}

/* Scenario 2: the car turns, and somebody is on the road that it turns into.
   Scenario 3: somebody runs onto the road from the side. The path is from the sensor fusion. */
static void Fcw_CheckSide(float32 Ttc, const Assist_TripType *Trip, boolean PathIsCrossed)
{
  if ((Trip->TurnSignal != TURN_OFF) && (Trip->SteeringAngle > FCW_ANGLE_TURN))
  {
    if (Ttc < FCW_TTC_TURN)
    {
      Fcw_Level_en = FCW_ACUTE_WARNING;
      Fcw_State_en = ASSIST_ACTIVE;
    }
  }
  else if (PathIsCrossed && (Trip->Speed < FCW_SPEED_CROSSING))
  {
    Fcw_Level_en = FCW_ACUTE_WARNING;
    Fcw_State_en = ASSIST_ACTIVE;
  }
}

/* Called every 50 ms */
void Fcw_MainFunction(void)
{
  Assist_SensorsType Sensors;
  Assist_TripType Trip;
  boolean PathIsCrossed = FALSE;
  float32 Ttc = 0.0f;

  (void)Rte_Read_RP_Sensors_State(&Sensors);
  (void)Rte_Read_RP_Trip_State(&Trip);
  (void)Rte_Read_RP_Object_Ttc(&Ttc);
  (void)Rte_Read_RP_Fusion_PathIsCrossed(&PathIsCrossed);

  Fcw_Level_en = FCW_NO_WARNING;
  if (Fcw_HasFault(&Sensors))
  {
    Fcw_State_en = ASSIST_FAULT;
  }
  else
  {
    Fcw_State_en = ASSIST_STANDBY;
    Fcw_CheckAhead(Ttc);
    Fcw_CheckSide(Ttc, &Trip, PathIsCrossed);
  }
  (void)Rte_Write_PP_Fcw_State(Fcw_State_en);
  (void)Rte_Write_PP_Fcw_Level(Fcw_Level_en);
}
