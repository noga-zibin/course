module.exports = {
  projects: ['ios', 'android'].map(platform => ({
    preset: 'jest-expo/' + platform,
    testMatch: ['<rootDir>/tests/components/**/*.test.tsx'],
  })),
};
