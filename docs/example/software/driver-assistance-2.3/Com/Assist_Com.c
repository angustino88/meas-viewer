/* Between the functions and the signals on CAN 1. */
#include "Assist_Types.h"
#include "Com.h"

/* Messages from the sensors: called when they were received */
void Assist_ReceiveSensors(void)
{
  Assist_SensorsType Sensors;

  (void)Com_ReceiveSignal(ComConf_ComSignal_Radar_Fail, &Sensors.RadarFailed);
  (void)Com_ReceiveSignal(ComConf_ComSignal_Radar_Blind, &Sensors.RadarBlind);
  (void)Com_ReceiveSignal(ComConf_ComSignal_Cam_Fail, &Sensors.CameraFailed);
  (void)Rte_Write_PP_Sensors_State(&Sensors);
}

/* Messages with the lights, the steering wheel and the speed */
void Assist_ReceiveTrip(void)
{
  Assist_TripType Trip;
  float32 Angle = 0.0f;

  (void)Com_ReceiveSignal(ComConf_ComSignal_TurnSignal, &Trip.TurnSignal);
  (void)Com_ReceiveSignal(ComConf_ComSignal_SteeringWheelAngle, &Angle);
  (void)Com_ReceiveSignal(ComConf_ComSignal_VehicleSpeed, &Trip.Speed);
  Trip.SteeringAngle = (Angle < 0.0f) ? -Angle : Angle;
  (void)Rte_Write_PP_Trip_State(&Trip);
}

/* BrakeAssist 0x501 and ACC_Info 0x500, every 50 ms */
void Assist_SendStates(void)
{
  Assist_StateType State;
  Fcw_LevelType Level;

  (void)Rte_Read_RP_Aeb_State(&State);
  (void)Com_SendSignal(ComConf_ComSignal_AEB_Status, &State);
  (void)Rte_Read_RP_Fcw_State(&State);
  (void)Com_SendSignal(ComConf_ComSignal_FCW_Status, &State);
  (void)Rte_Read_RP_Fcw_Level(&Level);
  (void)Com_SendSignal(ComConf_ComSignal_FCW_Warning, &Level);
  (void)Rte_Read_RP_Acc_State(&State);
  (void)Com_SendSignal(ComConf_ComSignal_ACC_Status, &State);
}
