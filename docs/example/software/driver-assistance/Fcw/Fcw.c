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

/* Called every 50 ms */
void Fcw_MainFunction(void)
{
  Assist_SensorsType Sensors;
  float32 Ttc = 0.0f;

  (void)Rte_Read_RP_Sensors_State(&Sensors);
  (void)Rte_Read_RP_Object_Ttc(&Ttc);

  if (Fcw_HasFault(&Sensors))
  {
    Fcw_State_en = ASSIST_FAULT;
    Fcw_Level_en = FCW_NO_WARNING;
  }
  else
  {
    Fcw_Level_en = Fcw_LevelOf(Ttc);
    Fcw_State_en = (Fcw_Level_en == FCW_NO_WARNING) ? ASSIST_STANDBY : ASSIST_ACTIVE;
  }
  (void)Rte_Write_PP_Fcw_State(Fcw_State_en);
  (void)Rte_Write_PP_Fcw_Level(Fcw_Level_en);
}
