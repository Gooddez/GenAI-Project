from flask import Flask, request, jsonify
import joblib
import numpy as np
from flask_cors import CORS

app = Flask(__name__)
CORS(app)

# โหลดโมเดลและ scaler ที่บันทึกไว้
model = joblib.load('saved_models/water_model.pkl')
scaler = joblib.load('saved_models/scaler.pkl')

@app.route('/predict_water', methods=['POST'])
def predict_water():
    try:
        data = request.get_json(force=True)
        features = np.array([[
            data['temperature'],
            data['air_humidity'],
            data['solar_radiation'],
            data['rainfall'],
            data['soil_moisture'],
            data['soil_type']
        ]])

        features_scaled = scaler.transform(features)
        prediction = model.predict(features_scaled)[0]
        if data['soil_moisture'] > 70: # กำหนดค่า soil moisture ที่ถือว่ามากเกินไป
            prediction = 0
        return jsonify({
            'recommended_water_applied': round(prediction, 2)
        })
    except Exception as e:
        return jsonify({'error': str(e)}), 400

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)