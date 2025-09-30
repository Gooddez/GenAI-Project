import requests
import pandas as pd
from datetime import datetime, timedelta

# --- 1. การตั้งค่า (Configuration) ---
# ระบุพิกัดไร่อ้อยของคุณ
FARM_LATITUDE = 13.7299
FARM_LONGITUDE = 100.7782


# URL ของ API คำนวณความต้องการน้ำของคุณ
WATER_DEMAND_API_URL = "http://127.0.0.1:5000/predict_water"

# --- การตั้งค่าตรรกะการตัดสินใจขั้นสูง ---
IRRIGATION_DECISION_WINDOW_HOURS = 48  # กรอบเวลาที่พิจารณา (ชม.)

# เกณฑ์เกี่ยวกับฝน
RAIN_PROBABILITY_THRESHOLD = 60         # โอกาสฝนตก (%)
HEAVY_RAIN_THRESHOLD_MM = 5.0           # ปริมาณฝนที่ถือว่า "หนัก" (mm/hr)

# เกณฑ์การให้น้ำสำรอง (Bridge Watering)
CRITICAL_SOIL_MOISTURE = 35.0           # % ความชื้นในดินขั้นต่ำที่ยอมรับได้
ESTIMATED_ET_RATE_PER_HOUR = 0.4        # % อัตราการคายระเหยของน้ำโดยเฉลี่ยต่อชั่วโมง (ต้องปรับให้เข้ากับพื้นที่จริง)

# --- 2. ฟังก์ชันหลัก ---

def get_weather_forecast(latitude, longitude, forecast_days=3):
    """ดึงข้อมูลพยากรณ์อากาศรายชั่วโมง"""
    print(f"กำลังดึงข้อมูลพยากรณ์อากาศสำหรับพิกัด: Lat={latitude}, Lon={longitude}...")
    try:
        url = (
            "https://api.open-meteo.com/v1/forecast"
            f"?latitude={latitude}&longitude={longitude}"
            "&hourly=precipitation_probability,precipitation"
            "&timezone=Asia/Bangkok"
            f"&forecast_days={forecast_days}"
        )
        response = requests.get(url, timeout=15)
        response.raise_for_status()
        data = response.json()
        df = pd.DataFrame(data['hourly'])
        df['time'] = pd.to_datetime(df['time'])
        print(df)
        print("ดึงข้อมูลพยากรณ์อากาศสำเร็จ!")
        return df
    except requests.exceptions.RequestException as e:
        print(f"เกิดข้อผิดพลาดในการดึงข้อมูลพยากรณ์อากาศ: {e}")
        return None

def get_sugarcane_water_demand_from_api():
    """ดึงข้อมูลความต้องการน้ำจาก API ของคุณ"""
    print("กำลังเรียก API เพื่อคำนวณความต้องการน้ำ...")
    
    # *** ส่วนนี้คือการจำลองข้อมูลจาก IoT ***
    iot_data = {
        'temperature': 28.5, 'air_humidity': 75.0, 'solar_radiation': 650.0,
        'rainfall': 0.0, 'soil_moisture': 45.0, 'soil_type': 1.0
    }
    print(f"ข้อมูลจากเซ็นเซอร์ (จำลอง): {iot_data}")

    try:
        response = requests.post(WATER_DEMAND_API_URL, json=iot_data, timeout=10)
        response.raise_for_status()
        result = response.json()
        # ส่งคืนทั้งค่าความต้องการน้ำ และความชื้นปัจจุบันเพื่อใช้ในตรรกะใหม่
        return result['recommended_water_applied'], iot_data['soil_moisture']
    except Exception as e:
        print(f"เกิดข้อผิดพลาดในการเรียก API คำนวณความต้องการน้ำ: {e}")
        return None, None

def make_irrigation_decision(weather_df, water_needed_mm, current_soil_moisture):
    """
    ตรรกะการตัดสินใจเวอร์ชันอัปเกรด
    ใช้ข้อมูลพยากรณ์อากาศ 48 ชั่วโมงข้างหน้าเพื่อตัดสินใจ
    """
    if weather_df is None or water_needed_mm is None:
        return "ไม่สามารถตัดสินใจได้", "เนื่องจากข้อมูลไม่ครบถ้วน"

    now = datetime.now()
    forecast_window = weather_df[weather_df['time'].between(now, now + timedelta(hours=IRRIGATION_DECISION_WINDOW_HOURS))]

    # --- ตรรกะใหม่: ตรวจสอบความจำเป็นในการให้น้ำสำรอง (Bridge Watering) ---
    first_significant_rain = forecast_window[
        (forecast_window['precipitation_probability'] > RAIN_PROBABILITY_THRESHOLD) &
        (forecast_window['precipitation'] > 1.0) # ฝนที่มีนัยสำคัญ
    ].iloc[0] if not forecast_window[
        (forecast_window['precipitation_probability'] > RAIN_PROBABILITY_THRESHOLD) &
        (forecast_window['precipitation'] > 1.0)
    ].empty else None

    if first_significant_rain is not None:
        hours_until_rain = (first_significant_rain['time'] - now).total_seconds() / 3600
        
        # คาดการณ์ความชื้นในดิน ณ เวลาที่ฝนจะตก
        projected_moisture_loss = hours_until_rain * ESTIMATED_ET_RATE_PER_HOUR
        projected_soil_moisture = current_soil_moisture - projected_moisture_loss

        if projected_soil_moisture < CRITICAL_SOIL_MOISTURE:
            # คำนวณปริมาณน้ำสำรองที่ต้องให้เพื่อประคองความชื้นไม่ให้ต่ำกว่าจุดวิกฤต
            moisture_to_add = CRITICAL_SOIL_MOISTURE - projected_soil_moisture
            bridge_water_mm = moisture_to_add * 0.5 # ตัวคูณนี้อาจต้องปรับเทียบกับชนิดดินจริง
            
            decision = f"ดำเนินการให้น้ำสำรอง ({bridge_water_mm:.2f} mm)"
            reason = (f"เพื่อประคองความชื้นไม่ให้ต่ำกว่า {CRITICAL_SOIL_MOISTURE}% "
                        "ก่อนที่ฝนจะตกในอีก {hours_until_rain:.1f} ชั่วโมงข้างหน้า")
            return decision, reason

    # --- ตรรกะเดิม: หากไม่เข้าเงื่อนไขให้น้ำสำรอง ก็จะตรวจสอบฝนหนักและฝนสะสม ---
    total_expected_rain = 0
    for index, hour_data in forecast_window.iterrows():
        prob = hour_data['precipitation_probability']
        amount = hour_data['precipitation']
        
        # 1. ตรวจสอบฝนหนัก
        if prob > RAIN_PROBABILITY_THRESHOLD and amount > HEAVY_RAIN_THRESHOLD_MM:
            time_str = hour_data['time'].strftime('%Y-%m-%d %H:%M')
            decision = "งดการให้น้ำ"
            reason = (f"เนื่องจากคาดการณ์ว่าฝนจะตกหนักเวลาประมาณ {time_str} "
                        f"ด้วยโอกาส {prob}% (ปริมาณ {amount:.1f} mm)")
            return decision, reason

        # 2. คำนวณฝนสะสม
        if prob > RAIN_PROBABILITY_THRESHOLD:
            total_expected_rain += amount

    # 3. ตรวจสอบฝนสะสม
    if total_expected_rain >= water_needed_mm:
        decision = "งดการให้น้ำ"
        reason = (f"เนื่องจากปริมาณน้ำฝนรวมที่คาดว่าจะได้รับ ({total_expected_rain:.1f} mm) เพียงพอต่อความต้องการ")
        return decision, reason

    # 4. หากไม่เข้าเงื่อนไขเกี่ยวกับฝนเลย
    decision = f"ดำเนินการให้น้ำตามแผน ({water_needed_mm:.2f} mm)"
    reason = f"เนื่องจากไม่พบพยากรณ์ฝนตกที่มีนัยสำคัญใน {IRRIGATION_DECISION_WINDOW_HOURS} ชั่วโมงข้างหน้า"
    return decision, reason

# --- 3. ส่วนของการรันโปรแกรม ---
if __name__ == "__main__":
    print("===== ระบบช่วยตัดสินใจการให้น้ำในไร่อ้อย (v3 - Advanced Logic) =====")
    
    # 1. ดึงข้อมูลความต้องการน้ำและความชื้นปัจจุบันจาก API
    water_demand, current_moisture = get_sugarcane_water_demand_from_api()
    
    # 2. ดึงข้อมูลพยากรณ์อากาศ
    weather_data = get_weather_forecast(FARM_LATITUDE, FARM_LONGITUDE)
    
    # 3. นำข้อมูลทั้งหมดมาประกอบการตัดสินใจ
    final_decision, decision_reason = make_irrigation_decision(weather_data, water_demand, current_moisture)
    
    # 4. แสดงผลลัพธ์
    print("\n-------------------------------------------")
    print(f"  ผลการตัดสินใจ: {final_decision}")
    print(f"        เหตุผล: {decision_reason}")
    print("-------------------------------------------")