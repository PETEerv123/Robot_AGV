

#include "01_program.h"
#include "03_motor_control.h"
#include "Adafruit_BNO08x.h"
#include "define.h"
#include <Arduino.h>
#include <stdio.h>
#include <stdlib.h>
/*Configure Library*/
Motor_Encoder motor_FL;
Motor_Encoder motor_FR;
Motor_Encoder motor_BL;
Motor_Encoder motor_BR;

Adafruit_BNO08x bno08x(-1);
sh2_SensorValue_t imuValue;
/*Private Marco*/
#define kp 220.0f
#define ki 900.0f
#define kd 0.0f

volatile bool flag_checkcom;
unsigned long lastcomtime;
String inputString = "";
char CMD[10];
volatile bool stringComplete;
float vTarget[4];
float vx, vy, wz;
double posX,posY;
double realposX,realposY;
float theta_fused = 0.0;
unsigned long last_time = 0;
float imuYaw = 0.0f;
/*Private Variables*/
void set_up(void) {
  Serial.begin(115200);
  Wire.begin();
  Serial.println("Mototion Control Systems");
  if (!bno08x.begin_I2C()) {
    Serial.println("BNO085 not detected");
    while (1);
  } else {
    Serial.println("BNO085 Init Success");
  }
  bno08x.enableReport(SH2_GAME_ROTATION_VECTOR);

  /*Config Front Left*/
  motor_FL.Motor_Encoder_Pin.encoder.pinA = PIN_ENCODER_FL_A;
  motor_FL.Motor_Encoder_Pin.encoder.pinB = PIN_ENCODER_FL_B;
  motor_FL.Motor_Encoder_Pin.encoder.id   = 0;

  motor_FL.Motor_Encoder_Pin.RPWM_pin = PIN_MOTOR_FL_RPWM;
  motor_FL.Motor_Encoder_Pin.LPWM_pin = PIN_MOTOR_FL_LPWM;
  motor_FL.Motor_Encoder_Pin.REN_pin  = PIN_MOTOR_FL_REN;
  motor_FL.Motor_Encoder_Pin.LEN_pin  = PIN_MOTOR_FL_LEN;

  Motor_Encoder_Init(&motor_FL);
  Motor_Encoder_SetSpeedPID(&motor_FL, kp, ki, kd, 255);
  Motor_Encoder_ResetSpeedPID(&motor_FL);
  /*Config Front Right*/
  motor_FR.Motor_Encoder_Pin.encoder.pinA = PIN_ENCODER_FR_A;
  motor_FR.Motor_Encoder_Pin.encoder.pinB = PIN_ENCODER_FR_B;
  motor_FR.Motor_Encoder_Pin.encoder.id   = 1;

  motor_FR.Motor_Encoder_Pin.RPWM_pin = PIN_MOTOR_FR_RPWM;
  motor_FR.Motor_Encoder_Pin.LPWM_pin = PIN_MOTOR_FR_LPWM;
  motor_FR.Motor_Encoder_Pin.REN_pin  = PIN_MOTOR_FR_REN;
  motor_FR.Motor_Encoder_Pin.LEN_pin  = PIN_MOTOR_FR_LEN;

  Motor_Encoder_Init(&motor_FR);
  Motor_Encoder_SetSpeedPID(&motor_FR, kp, ki, kd, 255);
  Motor_Encoder_ResetSpeedPID(&motor_FR);
  /*Config Back Left*/
  motor_BL.Motor_Encoder_Pin.encoder.pinA = PIN_ENCODER_BL_A;
  motor_BL.Motor_Encoder_Pin.encoder.pinB = PIN_ENCODER_BL_B;
  motor_BL.Motor_Encoder_Pin.encoder.id   = 2;

  motor_BL.Motor_Encoder_Pin.RPWM_pin = PIN_MOTOR_BL_RPWM;
  motor_BL.Motor_Encoder_Pin.LPWM_pin = PIN_MOTOR_BL_LPWM;
  motor_BL.Motor_Encoder_Pin.REN_pin  = PIN_MOTOR_BL_REN;
  motor_BL.Motor_Encoder_Pin.LEN_pin  = PIN_MOTOR_BL_LEN;

  Motor_Encoder_Init(&motor_BL);
  Motor_Encoder_SetSpeedPID(&motor_BL, kp, ki, kd, 255);
  Motor_Encoder_ResetSpeedPID(&motor_BL);
  /*Config Back Right*/
  /*Config Back Left*/
  motor_BR.Motor_Encoder_Pin.encoder.pinA = PIN_ENCODER_BR_A;
  motor_BR.Motor_Encoder_Pin.encoder.pinB = PIN_ENCODER_BR_B;
  motor_BR.Motor_Encoder_Pin.encoder.id   = 3;

  motor_BR.Motor_Encoder_Pin.RPWM_pin = PIN_MOTOR_BR_RPWM;
  motor_BR.Motor_Encoder_Pin.LPWM_pin = PIN_MOTOR_BR_LPWM;
  motor_BR.Motor_Encoder_Pin.REN_pin  = PIN_MOTOR_BR_REN;
  motor_BR.Motor_Encoder_Pin.LEN_pin  = PIN_MOTOR_BR_LEN;

  Motor_Encoder_Init(&motor_BR);
  Motor_Encoder_SetSpeedPID(&motor_BR, kp, ki, kd, 255);
  Motor_Encoder_ResetSpeedPID(&motor_BR);
}
void main_loop(void) {
  unsigned long now = millis();
  float dt = (now - last_time) / 1000.0f; 
  if (dt < 0.01f) return;  // 100ssssssssssssssssssssssssssssssssssssssssssssssssss Hz
  last_time = now;
  if (stringComplete) {
     if(strncmp(CMD,"nav2",4) == 0){
      float vy_corrected = -vy;

      vTarget[0] = vx + vy_corrected - wz * (d - L); // FL
      vTarget[1] = vx - vy_corrected - wz * (d - L); // BL
      vTarget[2] = vx + vy_corrected + wz * (d - L); // BR
      vTarget[3] = vx - vy_corrected + wz * (d - L); // FR
      
     }else if(strncmp(CMD,"rst",3) == 0){
      posX = realposX;
      posY = realposY;
     }
//      Serial.print(CMD); Serial.print(",");
//      Serial.print(vx); Serial.print(",");
//      Serial.print(vy); Serial.print(",");
//      Serial.print(wz); 
//      Serial.print(posX);Serial.print(",");
//      Serial.print(posY);Serial.print(",");
//      Serial.println("");
    stringComplete = false;
  }else if(flag_checkcom){
      if(millis() - lastcomtime >= 1000){
        lastcomtime = millis();
        flag_checkcom = false;
        vTarget[0] = 0;      // FL
        vTarget[1] = 0;      // BL
        vTarget[2] = 0;      // BR
        vTarget[3] = 0;      // FR
      }
    }

  Motor_Encoder_SpeedPID_Procces(&motor_FL, -vTarget[0]); //m/s
  Motor_Encoder_SpeedPID_Procces(&motor_BL, -vTarget[1]);
  Motor_Encoder_SpeedPID_Procces(&motor_BR, vTarget[2]);
  Motor_Encoder_SpeedPID_Procces(&motor_FR, vTarget[3]);
  motor_FL.speedInfo.rps = -motor_FL.speedInfo.rps;
  motor_BL.speedInfo.rps = -motor_BL.speedInfo.rps;
  float Vx_est =  (WHEEL_CIRC * (motor_FL.speedInfo.rps + motor_BL.speedInfo.rps + motor_BR.speedInfo.rps + motor_FR.speedInfo.rps)) / 4.0f;
  float Vy_est =  (WHEEL_CIRC * (motor_FL.speedInfo.rps - motor_BL.speedInfo.rps + motor_BR.speedInfo.rps - motor_FR.speedInfo.rps)) / 4.0f;
  float wz_est =  (WHEEL_CIRC * (-motor_FL.speedInfo.rps - motor_BL.speedInfo.rps + motor_BR.speedInfo.rps + motor_FR.speedInfo.rps )) / (4.0f * (d - L));
  if (bno08x.getSensorEvent(&imuValue)) {
    if (imuValue.sensorId == SH2_GAME_ROTATION_VECTOR) {
      float qw = imuValue.un.gameRotationVector.real;
      float qx = imuValue.un.gameRotationVector.i;
      float qy = imuValue.un.gameRotationVector.j;
      float qz = imuValue.un.gameRotationVector.k;

      imuYaw = atan2( 2.0 * (qw * qz + qx * qy),1.0 - 2.0 * (qy * qy + qz * qz));
    }
  }
  const float ALPHA = 0.95;
  float theta_enc = theta_fused + wz_est * dt;
  theta_fused = ALPHA * theta_enc + (1.0 - ALPHA) * imuYaw;

  posX += (Vx_est * cos(imuYaw) - Vy_est * sin(imuYaw)) * dt;
  posY += (Vx_est * sin(imuYaw) + Vy_est * cos(imuYaw)) * dt;

  Serial.print("odom_raw");Serial.print(",");
  Serial.print(Vx_est, 3); Serial.print(",");
  Serial.print(Vy_est, 3); Serial.print(",");
  Serial.print(wz_est, 3); Serial.print(",");
  Serial.print(imuYaw, 3); Serial.print(",");
  Serial.print(posX,3);    Serial.print(",");
  Serial.println(posY,3);
}
void serialEvent() {
  while (Serial.available()) {
    char inChar = (char)Serial.read();
    inputString += inChar;
    if (inChar == '\n') {
      char buf[64];
      flag_checkcom = true;
      lastcomtime = millis();
      inputString.toCharArray(buf, sizeof(buf));
      char *token = strtok(buf, ",");

      strncpy(CMD,token,sizeof(CMD));
     if(strncmp(CMD,"nav2",4) == 0){
      token = strtok(NULL, ",");
      vx = atof(token);

      token = strtok(NULL, ",");
      vy = atof(token);

      token = strtok(NULL, ",");
      wz = atof(token);
      stringComplete = true;
     }else if(strncmp(CMD,"rst",3) == 0){
      token = strtok(NULL, ",");
      realposX = atof(token);
      token = strtok(NULL, ",");
      realposY = atof(token);
      stringComplete = true;
     }
      inputString = "";
    }
  }
}
