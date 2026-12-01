/** @type {import('tailwindcss').Config} */

// All colours resolve to CSS variables defined in src/index.css (light on :root, dark on .dark),
// so components use one semantic class (e.g. `bg-surface`) instead of light/dark pairs.
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'system-ui', '-apple-system', 'BlinkMacSystemFont', 'Segoe UI', 'Roboto', 'sans-serif'],
        display: ['Inter', 'system-ui', 'sans-serif'],
      },
      colors: {
        canvas: token('canvas'),
        surface: token('surface'),
        raised: token('raised'),
        line: { DEFAULT: token('line'), strong: token('line-strong') },
        ink: { DEFAULT: token('ink'), 2: token('ink-2') },
        muted: token('muted'),
        accent: { DEFAULT: token('accent'), ink: token('accent-ink') },
        aqi: {
          good: token('aqi-good'),
          moderate: token('aqi-moderate'),
          usg: token('aqi-usg'),
          unhealthy: token('aqi-unhealthy'),
          very: token('aqi-very'),
          hazard: token('aqi-hazard'),
        },
      },
      borderRadius: {
        card: '14px',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(4px)' },
          to: { opacity: '1', transform: 'none' },
        },
      },
      animation: {
        'fade-in': 'fade-in 180ms ease-out',
      },
      boxShadow: {
        card: '0 1px 2px rgb(16 24 40 / 0.04), 0 1px 3px rgb(16 24 40 / 0.06)',
        pop: '0 12px 32px -8px rgb(16 24 40 / 0.18), 0 4px 8px -4px rgb(16 24 40 / 0.08)',
      },
    },
  },
  plugins: [],
};
