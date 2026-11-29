// StudySlapper - Seeed XIAO nRF52840 Sense: the wireless "is she writing?" sensor.
// Strap it to the back of the writing hand. It sends its built-in motion sensor to the laptop over
// Bluetooth (it shows up as "StudySlapperHand"), so it only needs a small battery, no cable.
// The servos are the Pico's job (firmware/studyslapper_pico), which stays on the USB wire.
//
// Arduino IDE: board package "Seeed nRF52 mbed-enabled Boards" -> board "XIAO nRF52840 Sense"
//              library "ArduinoBLE"      (nothing else: the motion sensor is read directly)
// Power:       USB while testing; for wearing it, a 3.7 V LiPo on the BAT+ / BAT- pads underneath.
//
// Out, 50 times a second:  Bluetooth:  Ggx,gy,gz          (tenths of deg/s)
//                          USB:        ax,ay,az,gx,gy,gz  (g and deg/s) - only for looking at in the Arduino serial monitor
// Blue LED on = the laptop is connected. Red LED blinking = the motion sensor did not start.

#include <ArduinoBLE.h>
#include <Wire.h>

// a wireless serial port (the standard "Nordic UART" service); the laptop listens on the TX characteristic
BLEService uart("6E400001-B5A3-F393-E0A9-E50E24DCCA9E");
BLECharacteristic txChar("6E400003-B5A3-F393-E0A9-E50E24DCCA9E", BLENotify, 20);
BLECharacteristic rxChar("6E400002-B5A3-F393-E0A9-E50E24DCCA9E", BLEWrite | BLEWriteWithoutResponse, 20);

// the built-in LSM6DS3TR-C motion sensor sits on the second I2C bus
const uint8_t IMU = 0x6A;
unsigned long nextSample = 0;

void imuWrite(uint8_t reg, uint8_t value) {
  Wire1.beginTransmission(IMU);
  Wire1.write(reg);
  Wire1.write(value);
  Wire1.endTransmission();
}

// reads three 16-bit values starting at `reg`; false if the sensor did not answer
bool imuRead3(uint8_t reg, int16_t out[3]) {
  Wire1.beginTransmission(IMU);
  Wire1.write(reg);
  if (Wire1.endTransmission(false) != 0) return false;
  if (Wire1.requestFrom(IMU, (uint8_t)6) != 6) return false;
  for (int i = 0; i < 3; i++) {
    uint8_t lo = Wire1.read(), hi = Wire1.read();
    out[i] = (int16_t)((hi << 8) | lo);
  }
  return true;
}

void fail() {                         // blink red for ever
  while (true) {
    Serial.println("IMU error");
    digitalWrite(LEDR, !digitalRead(LEDR));
    delay(300);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(LEDB, OUTPUT);
  pinMode(LEDR, OUTPUT);
  digitalWrite(LEDB, HIGH);           // the XIAO's LEDs are on when the pin is LOW
  digitalWrite(LEDR, HIGH);

  pinMode(PIN_LSM6DS3TR_C_POWER, OUTPUT);   // the motion sensor is powered straight from this pin (P1.08)...
  NRF_P1->PIN_CNF[8] = (GPIO_PIN_CNF_DIR_Output << GPIO_PIN_CNF_DIR_Pos)          // ...so make it a strong output,
                     | (GPIO_PIN_CNF_INPUT_Disconnect << GPIO_PIN_CNF_INPUT_Pos)  // or the sensor can fail to start
                     | (GPIO_PIN_CNF_DRIVE_H0H1 << GPIO_PIN_CNF_DRIVE_Pos);
  digitalWrite(PIN_LSM6DS3TR_C_POWER, HIGH);
  delay(100);
  Wire1.begin();
  int16_t probe[3];
  if (!imuRead3(0x22, probe)) fail();
  imuWrite(0x10, 0x48);               // accelerometer: 104 Hz, +-4 g
  imuWrite(0x11, 0x4C);               // gyroscope:     104 Hz, +-2000 deg/s

  if (!BLE.begin()) fail();
  BLE.setLocalName("StudySlapperHand");
  BLE.setDeviceName("StudySlapperHand");
  BLE.setConnectionInterval(6, 12);   // 7.5 - 15 ms: keeps 50 readings a second flowing
  uart.addCharacteristic(txChar);
  uart.addCharacteristic(rxChar);
  BLE.addService(uart);
  BLE.advertise();
}

void loop() {
  BLE.poll();
  unsigned long now = millis();
  if (now < nextSample) return;
  nextSample = now + 20;

  int16_t g[3], a[3];
  if (!imuRead3(0x22, g) || !imuRead3(0x28, a)) return;      // skip a bad reading
  // at +-2000 deg/s one step is 0.07 deg/s; at +-4 g one step is 0.000122 g
  float gx = g[0] * 0.07f, gy = g[1] * 0.07f, gz = g[2] * 0.07f;

  bool connected = BLE.connected();
  digitalWrite(LEDB, connected ? LOW : HIGH);
  if (connected && txChar.subscribed()) {
    // one Bluetooth packet holds 20 characters, so cap each number at 4 digits (999.9 deg/s: far past "waving")
    char line[24];
    int n = snprintf(line, sizeof(line), "G%d,%d,%d\n", constrain((int)(gx * 10), -9999, 9999),
                     constrain((int)(gy * 10), -9999, 9999), constrain((int)(gz * 10), -9999, 9999));
    txChar.writeValue((const uint8_t *)line, n);
  }
  if (Serial) {
    Serial.print(a[0] * 0.000122f, 3); Serial.print(',');
    Serial.print(a[1] * 0.000122f, 3); Serial.print(',');
    Serial.print(a[2] * 0.000122f, 3); Serial.print(',');
    Serial.print(gx, 2); Serial.print(',');
    Serial.print(gy, 2); Serial.print(',');
    Serial.println(gz, 2);
  }
}
