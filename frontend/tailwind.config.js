/** @type {import('tailwindcss').Config} */
const interStack = [
  'Inter',
  '-apple-system',
  'BlinkMacSystemFont',
  'Segoe UI',
  'Roboto',
  'Helvetica',
  'Arial',
  'sans-serif',
];

export default {
  content: [
    "./index.html",
    "./src/**/*.{js,ts,jsx,tsx}",
  ],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        pastel: {
          canvas: '#fbf7f4',
          card: '#fdfaf7',
          input: '#f4ebe3',
          border: '#e6d8ce',
          pink: '#f7c2d2',
          pinkDark: '#f49ab4',
          yellow: '#f7d070',
          yellowLight: '#fde9a8',
          blue: '#cbe6f7',
          blueDark: '#89c6ef',
          dark: '#111113',
          muted: '#716a65',
        },
        brand: {
          50: '#fdf2f4',
          100: '#fce7eb',
          500: '#f472b6',
          600: '#db2777',
          700: '#be185d',
        },
        sidebar: {
          bg: '#0d0d0f',
          border: '#26262a',
          hover: '#1e1e24',
          active: '#27272a',
        }
      },
      // Inter is the sole platform typeface (including former mono usages)
      fontFamily: {
        sans: interStack,
        mono: interStack,
        serif: interStack,
      },
      fontWeight: {
        normal: '400',
        medium: '500',
        semibold: '600',
        bold: '700',
        extrabold: '700',
        black: '700',
      },
      boxShadow: {
        'subtle': '0 1px 2px 0 rgba(0, 0, 0, 0.05)',
        'card': '0 1px 3px 0 rgba(0, 0, 0, 0.06), 0 1px 2px -1px rgba(0, 0, 0, 0.06)',
        'modal': '0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 8px 10px -6px rgba(0, 0, 0, 0.1)',
      }
    },
  },
  plugins: [],
}
