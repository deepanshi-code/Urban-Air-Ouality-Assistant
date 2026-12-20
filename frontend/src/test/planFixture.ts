import type { DayPlan, PlanTimelineHour } from '../types/air';
import { aqiCategory } from '../utils/aqi';

const AQI_BY_HOUR = [210, 230, 250, 240, 220, 200, 190, 185, 180, 175, 170, 168, 140, 120, 110, 100, 120, 130, 160, 175, 180, 95, 90, 205];

/** 24 hours starting at 18:00 with exercise at 15:00 and airing out at 16:00 (tomorrow). */
export const planTimeline: PlanTimelineHour[] = AQI_BY_HOUR.map((aqi, i) => {
  const hour = (18 + i) % 24;
  return {
    hour,
    time_label: `${String(hour).padStart(2, '0')}:00`,
    aqi,
    aqi_category: aqiCategory(aqi),
    activity_ids: hour === 15 ? ['exercise'] : hour === 16 ? ['ventilate'] : [],
  };
});

export const planFixture: DayPlan = {
  city: 'New Delhi',
  data_source: 'open-meteo-live',
  sensitive_household: true,
  activities: [
    {
      id: 'exercise',
      label: 'Outdoor exercise',
      start: '15:00',
      end: '16:00',
      day: 'tomorrow',
      duration_min: 60,
      forecast_aqi: 95,
      forecast_pm25: 33,
      aqi_category: 'Moderate',
      dose_ug: 49.5,
      worst_time: '20:00',
      worst_dose_ug: 150,
      dose_saved_pct: 67,
      overlaps: false,
      tip: 'Keep the intensity moderate and stay away from main roads.',
    },
    {
      id: 'ventilate',
      label: 'Air out the home',
      start: '16:00',
      end: '16:20',
      day: 'tomorrow',
      duration_min: 20,
      forecast_aqi: 90,
      forecast_pm25: 30,
      aqi_category: 'Moderate',
      dose_ug: 5,
      worst_time: '20:00',
      worst_dose_ug: 5,
      dose_saved_pct: 0,
      overlaps: true,
      tip: 'Open windows wide for about 20 minutes.',
    },
  ],
  total_dose_ug: 54.5,
  total_worst_dose_ug: 155,
  total_dose_saved_pct: 65,
  timeline: planTimeline,
  assumptions: [
    { label: 'Hourly PM2.5', value: '24 h ML forecast for this city', status: 'Modelled' },
    { label: 'Breathing rate at rest', value: '0.5 m³/h', status: 'Assumption' },
    { label: 'AQI breakpoints', value: 'US EPA 2024', status: 'Sourced' },
  ],
};

export const emptyPlanFixture: DayPlan = { ...planFixture, activities: [], total_dose_ug: 0, total_worst_dose_ug: 0, total_dose_saved_pct: 0 };
