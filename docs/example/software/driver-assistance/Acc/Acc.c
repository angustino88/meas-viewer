#include "Acc.h"
#include "Assist_Cfg.h"

static Assist_StateType Acc_State_en = ASSIST_STANDBY;

/* Req ACC-03: a driver who touches the brake pedal switches the ACC off, until the driver switches it on again. */
static Assist_StateType Acc_NextState(boolean BrakePressed, boolean AccelPressed, boolean Requested)
{
  if (BrakePressed)
  {
    return ASSIST_STANDBY;
  }
  if (Acc_State_en == ASSIST_STANDBY)
  {
    return Requested ? ASSIST_ACTIVE : ASSIST_STANDBY;
  }
  return AccelPressed ? ASSIST_DRIVER_OVERRIDE : ASSIST_ACTIVE;
}

/* Called every 50 ms */
void Acc_MainFunction(void)
{
  boolean BrakePressed = FALSE;
  boolean AccelPressed = FALSE;
  boolean Requested = FALSE;
  Assist_SensorsType Sensors;

  (void)Rte_Read_RP_Pedals_BrakePressed(&BrakePressed);
  (void)Rte_Read_RP_Pedals_AccelPressed(&AccelPressed);
  (void)Rte_Read_RP_Switches_AccRequested(&Requested);
  (void)Rte_Read_RP_Sensors_State(&Sensors);

  if (Sensors.RadarFailed)
  {
    Acc_State_en = ASSIST_FAULT;
  }
  else if (Sensors.RadarBlind)
  {
    Acc_State_en = ASSIST_NOT_AVAILABLE;
  }
  else
  {
    Acc_State_en = Acc_NextState(BrakePressed, AccelPressed, Requested);
  }
  (void)Rte_Write_PP_Acc_State(Acc_State_en);
}
