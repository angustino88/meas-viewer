#ifndef ASSIST_CFG_H
#define ASSIST_CFG_H

#define AEB_TTC_BRAKE        (1.4f)  /* s, below this time to collision the car brakes by itself */
#define AEB_DECEL_FULL       (-9.0f) /* m/s2 */
#define FCW_TTC_EARLY        (3.0f)  /* s */
#define FCW_TTC_ACUTE        (2.2f)  /* s */
#define FCW_TTC_TURN         (4.0f)  /* s, earlier than ahead, because the driver looks to the side */
#define FCW_ANGLE_TURN       (90.0f) /* deg at the steering wheel, to both sides */
#define FCW_SPEED_CROSSING   (75.0f) /* km/h, a faster car cannot tell who will cross its path */
#define ACC_SPEED_MIN        (30.0f) /* km/h, the lowest speed that can be set */
#define ACC_DECEL_LIMIT      (-3.5f) /* m/s2 */

#endif
