// Copyright (c) 2026 wangzhidong2
// SPDX-License-Identifier: GPL-3.0-only

// ============================================================
//  温度传感器模块 - ESP32-S3 固件（DS18B20）
//  传感器：DS18B20 单总线数字温度传感器
//  功能：读取 1-Wire 总线上的 DS18B20，通过串口输出温度值
//  测量范围：-55 ~ +125 ℃（-10 ~ +85 ℃ 出厂精度 ±0.5 ℃）
//  分辨率：12 位（0.0625 ℃），一次转换最长约 750ms
//  数据格式：时间戳(ms),温度(℃)
//  转换算法：DallasTemperature 读取 scratchpad 的 16 位有符号温度值
//           （LSB = 0.0625 ℃）并换算成 ℃；上位机只做偏移校准
//  依赖库：OneWire（Paul Stoffregen）、DallasTemperature（Miles Burton）
//  详细说明：参见 README.md
// ============================================================

#include <OneWire.h>
#include <DallasTemperature.h>

#define ONE_WIRE_BUS 4          // GPIO4 → DS18B20 数据线 DQ（需 4.7kΩ 上拉到 3.3V）
#define SENSOR_INDEX 0          // 总线上的第几个探头（从 0 开始）
#define SAMPLE_INTERVAL_MS 1000 // 采样间隔 1000ms（12 位转换约需 750ms）
#define TEMP_RESOLUTION 12      // 12 位分辨率 = 0.0625 ℃

OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature sensors(&oneWire);

unsigned long lastSampleTime = 0;

void setup() {
  Serial.begin(115200);

  sensors.begin();
  sensors.setResolution(TEMP_RESOLUTION);

  // 启动信息
  Serial.println("DS18B20 Temperature Collector");
  Serial.println("- Bus pin: GPIO4");
  Serial.println("- Resolution: 12 bits (0.0625 C)");
  Serial.println("- Sample Rate: 1 Hz");
  Serial.print("- Devices found: ");
  Serial.println(sensors.getDeviceCount());

  int count = sensors.getDeviceCount();
  if (count == 0) {
    // 找不到探头：多半是接线错误或缺少 4.7kΩ 上拉电阻
    Serial.println("ERROR: DS18B20 not found, check wiring / 4.7k pull-up");
    Serial.flush();
    while (true) {
      delay(1000);  // 修复接线后按复位键重新开始
    }
  }

  Serial.println("START");
  delay(200);
}

void loop() {
  unsigned long currentTime = millis();

  // 按采样间隔读取温度并通过串口输出
  if (currentTime - lastSampleTime >= SAMPLE_INTERVAL_MS) {
    lastSampleTime = currentTime;

    sensors.requestTemperatures();  // 12 位模式下会阻塞约 750ms
    float tempC = sensors.getTempCByIndex(SENSOR_INDEX);

    // 库在断线/CRC 失败/供电不足等异常时返回 DEVICE_DISCONNECTED_C(-127)，
    // 部分版本还会返回更小的故障码；统一用 <= 判断，避免把故障值当温度输出
    if (isnan(tempC) || tempC <= DEVICE_DISCONNECTED_C) {
      // 运行中探头被拔掉 / 总线接触不良
      Serial.println("ERROR: DS18B20 disconnected");
      Serial.flush();
      delay(1000);
      return;
    }

    // 输出格式：时间戳(ms),温度(℃)（上位机可直接解析浮点温度）
    // 时间戳取转换完成后的时刻，避免把 750ms 转换耗时算到采样点上
    Serial.print(millis());
    Serial.print(",");
    Serial.println(tempC, 2);
  }

  delay(1);
}
