#include "Aeb.h"
#include "Assist_Cfg.h"

#define AEB_START_SEC_CODE
#include "Aeb_MemMap.h"

static VAR(Assist_StateType, AEB_VAR) Aeb_State_en = ASSIST_STANDBY;
static VAR(float32, AEB_VAR) Aeb_DecelRequest_f32 = 0.0f;

/* Req AEB-07: brakes by itself when a collision cannot be avoided any more.
   Req AEB-11: the driver who steers around the obstacle must not be disturbed. Then the AES helps, and the AEB waits. */
static FUNC(boolean, AEB_CODE) Aeb_IsAllowed(Assist_StateType AesState)
{
  return (boolean)(AesState != ASSIST_ACTIVE);
}

static FUNC(void, AEB_CODE) Aeb_Decide(Fcw_LevelType Level, float32 Ttc, Assist_StateType AesState)
{
  if (!Aeb_IsAllowed(AesState))
  {
    Aeb_State_en = ASSIST_DRIVER_OVERRIDE;
    Aeb_DecelRequest_f32 = 0.0f;
  }
#if (AEB_USE_FCW_LEVEL == STD_ON)
  else if ((Level == FCW_ACUTE_WARNING) && (Ttc < AEB_TTC_BRAKE))
  {
#else
  else if (Ttc < AEB_TTC_BRAKE)
  {
#endif
    Aeb_State_en = ASSIST_ACTIVE;
    Aeb_DecelRequest_f32 = AEB_DECEL_FULL;
  }
  else
  {
    Aeb_State_en = ASSIST_STANDBY;
    Aeb_DecelRequest_f32 = 0.0f;
  }
}

/* Called every 50 ms */
FUNC(void, AEB_CODE) Aeb_MainFunction(void)
{
  Fcw_LevelType Level = FCW_NO_WARNING;
  Assist_StateType AesState = ASSIST_OFF;
  float32 Ttc = 0.0f;
  Assist_SensorsType Sensors;

  (void)Rte_Read_RP_Fcw_Level(&Level);
  (void)Rte_Read_RP_Aes_State(&AesState);
  (void)Rte_Read_RP_Object_Ttc(&Ttc);
  (void)Rte_Read_RP_Sensors_State(&Sensors);

  if (Sensors.RadarFailed)
  {
    Aeb_State_en = ASSIST_FAULT;
    Aeb_DecelRequest_f32 = 0.0f;
  }
  else
  {
    Aeb_Decide(Level, Ttc, AesState);
  }
  (void)Rte_Write_PP_Aeb_State(Aeb_State_en);
  (void)Rte_Write_PP_Aeb_DecelRequest(Aeb_DecelRequest_f32);
}

#define AEB_STOP_SEC_CODE
#include "Aeb_MemMap.h"
