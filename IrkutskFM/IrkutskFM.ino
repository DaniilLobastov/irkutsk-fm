#include <avr/pgmspace.h>
#include <Wire.h>
#include <LiquidCrystal_I2C.h>

LiquidCrystal_I2C lcd(0x27, 16, 2);

const byte SDA_PIN = 6;
const byte SCL_PIN = 7;

const byte BTN_MINUS = 2;
const byte BTN_PLUS = 3;

// Иркутск. Частота в десятых долях МГц, название в ASCII для LCD1602.
struct Station {
  uint16_t tenthsMHz;
  char name[17];
};

const Station stations[] PROGMEM = {
  { 876, "Russkoe Radio"},
  { 881, "Mayak"},
  { 885, "Radio Vera"},
  { 889, "Nashe Radio"},
  { 893, "Radio Mir"},
  { 898, "Zvezda"},
  { 903, "Comedy Radio"},
  { 907, "Detskoe Radio"},
  { 911, "Dorozhnoe Radio"},
  { 915, "Radio KP"},
  { 992, "Vesti FM"},
  {1009, "Relax FM"},
  {1014, "Hit FM"},
  {1021, "Radio mCm"},
  {1026, "Novoe Radio"},
  {1031, "Iskatel"},
  {1038, "Europa Plus"},
  {1042, "Love Radio"},
  {1046, "Retro FM"},
  {1050, "Radio Rossii"},
  {1056, "Radio Shanson"},
  {1060, "Yumor FM"},
  {1064, "ENERGY"},
  {1071, "Avtoradio"},
  {1075, "Radio Dacha"},
};

const byte stationCount = sizeof(stations) / sizeof(stations[0]);
const uint16_t startTenthsMHz = 1021;
byte stationIndex = 0;

uint16_t currentFrequency() {
  return pgm_read_word(&stations[stationIndex].tenthsMHz);
}

bool radioOK = false;

const unsigned long debounceDelay = 50;

const byte buttonPins[2] = {
  BTN_MINUS, BTN_PLUS
};

bool lastReading[2] = {HIGH, HIGH};
bool buttonState[2] = {HIGH, HIGH};
unsigned long lastChange[2] = {0, 0};

void lowPin(byte pin) {
  digitalWrite(pin, LOW);
  pinMode(pin, OUTPUT);
}

void releasePin(byte pin) {
  digitalWrite(pin, LOW);
  pinMode(pin, INPUT);
}

void waitBus() {
  delayMicroseconds(40);
}

void startBus() {
  releasePin(SDA_PIN);
  waitBus();
  releasePin(SCL_PIN);
  waitBus();
  lowPin(SDA_PIN);
  waitBus();
  lowPin(SCL_PIN);
}

void stopBus() {
  lowPin(SDA_PIN);
  waitBus();
  releasePin(SCL_PIN);
  waitBus();
  releasePin(SDA_PIN);
  waitBus();
}

bool sendByte(byte data) {
  for (int i = 7; i >= 0; i--) {
    if (data & (1 << i))
      releasePin(SDA_PIN);
    else
      lowPin(SDA_PIN);

    waitBus();
    releasePin(SCL_PIN);
    waitBus();
    lowPin(SCL_PIN);
  }

  releasePin(SDA_PIN);
  waitBus();
  releasePin(SCL_PIN);
  waitBus();

  bool ack = !digitalRead(SDA_PIN);

  lowPin(SCL_PIN);
  return ack;
}

byte readByte(bool ack) {
  byte value = 0;
  releasePin(SDA_PIN);

  for (int i = 0; i < 8; i++) {
    waitBus();
    releasePin(SCL_PIN);
    waitBus();

    value <<= 1;
    value |= digitalRead(SDA_PIN);

    lowPin(SCL_PIN);
  }

  if (ack)
    lowPin(SDA_PIN);
  else
    releasePin(SDA_PIN);

  waitBus();
  releasePin(SCL_PIN);
  waitBus();
  lowPin(SCL_PIN);
  releasePin(SDA_PIN);

  return value;
}

bool writeReg(byte reg, uint16_t value) {
  startBus();

  bool ok = sendByte(0x22)
         && sendByte(reg)
         && sendByte(value >> 8)
         && sendByte(value & 0xFF);

  stopBus();

  if (!ok) {
    Serial.print("ERROR register 0x");
    Serial.println(reg, HEX);
  }

  delay(5);
  return ok;
}

bool readReg(byte reg, uint16_t &value) {
  startBus();

  if (!sendByte(0x22) || !sendByte(reg)) {
    stopBus();
    return false;
  }

  startBus();

  if (!sendByte(0x23)) {
    stopBus();
    return false;
  }

  byte hi = readByte(true);
  byte lo = readByte(false);

  stopBus();

  value = ((uint16_t)hi << 8) | lo;
  return true;
}

void showError() {
  lcd.clear();
  lcd.print("RADIO ERROR");
  lcd.setCursor(0, 1);
  lcd.print("Check I2C");

  Serial.println("RADIO ERROR");
}

void showStation() {
  char name[17];
  strcpy_P(name, stations[stationIndex].name);
  const uint16_t frequency = currentFrequency();

  lcd.clear();
  lcd.print(name);
  lcd.setCursor(0, 1);
  lcd.print(frequency / 10);
  lcd.print('.');
  lcd.print(frequency % 10);
  lcd.print(F(" MHz"));
  lcd.setCursor(11, 1);
  if (stationIndex + 1 < 10)
    lcd.print('0');
  lcd.print(stationIndex + 1);
  lcd.print('/');
  lcd.print(stationCount);

  Serial.print(name);
  Serial.print(' ');
  Serial.print(frequency / 10);
  Serial.print('.');
  Serial.print(frequency % 10);
  Serial.println(F(" MHz"));
}

bool tuneRadio() {
  // Нижняя граница диапазона 87,0 МГц. Один канал равен 100 кГц.
  const uint16_t channel = currentFrequency() - 870;

  if (!writeReg(0x03, (channel << 6) | 0x10))
    return false;

  uint16_t status;
  bool tuned = false;

  for (int i = 0; i < 50; i++) {
    delay(20);

    if (!readReg(0x0A, status))
      return false;

    if (status & 0x4000) {
      tuned = true;
      break;
    }
  }

  if (!writeReg(0x03, channel << 6))
    return false;

  if (!tuned) {
    Serial.println("Tune timeout");
    return false;
  }

  showStation();
  return true;
}

bool initRadio() {
  if (!writeReg(0x02, 0xC003))
    return false;

  delay(100);

  if (!writeReg(0x02, 0xE001))
    return false;

  delay(500);

  if (!writeReg(0x04, 0x0800))
    return false;

  if (!writeReg(0x05, 0x88AA))
    return false;

  return tuneRadio();
}

void changeStation(int direction) {
  if (!radioOK) {
    radioOK = initRadio();
  } else {
    stationIndex = (stationIndex + stationCount + direction) % stationCount;
    radioOK = tuneRadio();
  }

  if (!radioOK)
    showError();
}

bool buttonPressed(byte index) {
  bool reading = digitalRead(buttonPins[index]);

  if (reading != lastReading[index]) {
    lastChange[index] = millis();
    lastReading[index] = reading;
  }

  if (millis() - lastChange[index] >= debounceDelay) {
    if (reading != buttonState[index]) {
      buttonState[index] = reading;

      if (buttonState[index] == LOW)
        return true;
    }
  }

  return false;
}

void setup() {
  for (byte i = 0; i < stationCount; ++i) {
    if (pgm_read_word(&stations[i].tenthsMHz) == startTenthsMHz) {
      stationIndex = i;
      break;
    }
  }

  releasePin(SDA_PIN);
  releasePin(SCL_PIN);

  pinMode(BTN_MINUS, INPUT_PULLUP);
  pinMode(BTN_PLUS, INPUT_PULLUP);

  Serial.begin(9600);

  lcd.init();
  lcd.backlight();
  lcd.print("Starting FM...");

  delay(500);

  uint16_t chipID;

  if (readReg(0x00, chipID)) {
    Serial.print("Chip ID: 0x");
    Serial.println(chipID, HEX);
  }

  radioOK = initRadio();

  if (radioOK)
    Serial.println("RADIO OK");
  else
    showError();
}

void loop() {

  // Предыдущая станция
  if (buttonPressed(0)) {
    Serial.println("Button MINUS");
    changeStation(-1);
  }

  // Следующая станция
  if (buttonPressed(1)) {
    Serial.println("Button PLUS");
    changeStation(1);
  }

  // Управление через монитор порта
  if (Serial.available()) {
    char c = Serial.read();

    if (c == 'r') {
      radioOK = initRadio();

      if (!radioOK)
        showError();
    }

    if (c == '+')
      changeStation(1);

    if (c == '-')
      changeStation(-1);
  }

  // Проверка уровня сигнала
  static unsigned long last = 0;

  if (radioOK && millis() - last >= 2000) {
    last = millis();

    uint16_t status;

    if (readReg(0x0B, status)) {
      int rssi = (status >> 9) & 0x7F;

      Serial.print("RSSI: ");
      Serial.println(rssi);
    } else {
      Serial.println("I2C READ ERROR");
    }
  }
}