import type { ExpoConfig } from 'expo/config';
const projectId = process.env.EXPO_PUBLIC_EAS_PROJECT_ID || process.env.EAS_PROJECT_ID;
const testFlightRuntime = process.env.BUILDPLAY_TESTFLIGHT_RUNTIME;
if (testFlightRuntime && !projectId) {
  throw new Error('EXPO_PUBLIC_EAS_PROJECT_ID is required for TestFlight updates.');
}
const googleServicesFile = process.env.BUILDPLAY_GOOGLE_SERVICES_FILE;
const gameCenterEnabled = process.env.BUILDPLAY_GAME_CENTER_ENABLED === '1'
  && process.env.IOS_PORTAL_BUNDLE_ID === 'fun.buildplay.sample';
const playGames = process.env.BUILDPLAY_PLAY_GAMES_CONFIG && process.env.BUILDPLAY_VARIANT !== 'debug'
  ? JSON.parse(process.env.BUILDPLAY_PLAY_GAMES_CONFIG) : undefined;
if (playGames && (!/^\d+$/.test(playGames.appId) || !/^[A-Za-z0-9_-]+$/.test(playGames.leaderboardId)
  || (playGames.tokensLeaderboardId !== undefined && (typeof playGames.tokensLeaderboardId !== 'string'
    || !/^[A-Za-z0-9_-]+$/.test(playGames.tokensLeaderboardId) || playGames.tokensLeaderboardId === playGames.leaderboardId))
  || !playGames.badgeIds || Object.values(playGames.badgeIds).some(id => typeof id !== 'string' || !/^[A-Za-z0-9_-]+$/.test(id)))) {
  throw new Error('Invalid BUILDPLAY_PLAY_GAMES_CONFIG.');
}
const iosGoogleClientId = process.env.IOS_GOOGLE_CLIENT_ID?.trim();
if (iosGoogleClientId && !/^\d+-[a-z0-9]+\.apps\.googleusercontent\.com$/.test(iosGoogleClientId)) {
  throw new Error('IOS_GOOGLE_CLIENT_ID must be an iOS OAuth client ID.');
}
const iosPushEnabled = Boolean(projectId && process.env.BUILDPLAY_IOS_PUSH_ENABLED === '1');
// Exact public pages only. In particular /auth, API routes and /.well-known stay on the server.
const publicPages = ['/support', '/terms', '/child-safety', '/game-index', '/privacy', '/delete-account'];
const appLinkHosts = ['buildplay.fun', 'www.buildplay.fun'];
const androidVersionCodeValue = process.env.BUILDPLAY_ANDROID_VERSION_CODE ?? '2';
const androidVersionCode = Number(androidVersionCodeValue);
if (!/^[1-9]\d*$/.test(androidVersionCodeValue) || !Number.isSafeInteger(androidVersionCode) || androidVersionCode > 2100000000) {
  throw new Error('BUILDPLAY_ANDROID_VERSION_CODE must be a positive integer no greater than 2100000000');
}
const config: ExpoConfig = {
  name: 'BuildPlay', slug: 'buildplay', version: '2.0.0', scheme: 'buildplay',
  ...(testFlightRuntime ? {
    runtimeVersion: testFlightRuntime,
    updates: {
      enabled: true,
      url: `https://u.expo.dev/${projectId}`,
      requestHeaders: {'expo-channel-name': 'testflight'},
      checkAutomatically: 'ON_LOAD',
      fallbackToCacheTimeout: 0,
    },
  } : {updates: {enabled: false}}),
  orientation: 'default', userInterfaceStyle: 'dark', icon: './assets/icon.png',
  ios: { bundleIdentifier: process.env.IOS_PORTAL_BUNDLE_ID || 'edu.columbia.gameportal.starter', supportsTablet: true,
    ...(process.env.IOS_PORTAL_BUNDLE_ID === 'fun.buildplay.sample'
      ? {usesAppleSignIn: true, entitlements: {'com.apple.developer.applesignin': ['Default'],
        ...(gameCenterEnabled ? {'com.apple.developer.game-center': true} : {})}} : {}),
    associatedDomains: appLinkHosts.map(host => `applinks:${host}`),
    ...(iosGoogleClientId ? {scheme: iosGoogleClientId.split('.').reverse().join('.')} : {}),
    buildNumber: process.env.GITHUB_RUN_NUMBER ? `${process.env.GITHUB_RUN_NUMBER}.${process.env.GITHUB_RUN_ATTEMPT || '1'}` : '1',
    infoPlist: { ...(gameCenterEnabled ? {BuildPlayGameCenterEnabled: true} : {}), UIStatusBarStyle: 'UIStatusBarStyleLightContent', NSCameraUsageDescription: "Show your video during BuildPlay calls.", NSMicrophoneUsageDescription: "Talk with friends during BuildPlay calls.", ...(iosGoogleClientId ? {GIDClientID: iosGoogleClientId} : {}), ITSAppUsesNonExemptEncryption: false } },
  android: { package: process.env.BUILDPLAY_VARIANT === 'debug' ? 'fun.buildplay.debug' : 'fun.buildplay',
    permissions: ['android.permission.CAMERA','android.permission.RECORD_AUDIO','android.permission.MODIFY_AUDIO_SETTINGS'],
    blockedPermissions: ['android.permission.WRITE_CONTACTS'],
    intentFilters: [{action: 'VIEW', autoVerify: true,
      category: ['BROWSABLE', 'DEFAULT'],
      data: appLinkHosts.flatMap(host => [
        ...['', '/', '/portal', '/portal/', '/static/portal.html', '/static/welcome.html',
          '/static/app/', '/static/app/index.html', '/static/privacy.html', '/static/delete-account.html',
          ...publicPages.flatMap(path => [path, path + '/'])].map(path => ({scheme: 'https', host, path})),
        {scheme: 'https', host, pathPrefix: '/i/'},
        {scheme: 'https', host, pathPrefix: '/invite/'},
        {scheme: 'https', host, pathPrefix: '/match/'},
        {scheme: 'https', host, pathPrefix: '/puzzle/'},
        {scheme: 'https', host, pathPrefix: '/user/'},
        {scheme: 'https', host, pathPrefix: '/game/'},
      ])}],
    ...(googleServicesFile ? {googleServicesFile} : {}),
    // Keep the bubble and its tail within the adaptive icon mask.
    adaptiveIcon: { foregroundImage: './assets/android-adaptive-icon.png', backgroundColor: '#10141f' },
    allowBackup: false, versionCode: androidVersionCode },
  web: { bundler: 'metro', output: 'single', favicon: './assets/icon.png', name: 'BuildPlay' },
  experiments: { baseUrl: '/static/app' },
  plugins: [['expo-image-picker', {photosPermission: 'Choose photos and videos to send in BuildPlay chats.', cameraPermission: 'Show your video during BuildPlay calls.', microphonePermission: 'Talk with friends during BuildPlay calls.'}], ['expo-sharing', {
    ios: {enabled: true, activationRule: {supportsText: true, supportsWebUrlWithMaxCount: 10,
      supportsImageWithMaxCount: 10, supportsMovieWithMaxCount: 10, supportsFileWithMaxCount: 10, supportsAttachmentsWithMaxCount: 10}},
    android: {enabled: true, singleShareMimeTypes: ['*/*'], multipleShareMimeTypes: ['*/*']},
  }], ['expo-contacts', {contactsPermission:'Choose contacts to find friends. BuildPlay saves selected names, emails and phone numbers to your account for matching.'}], ['expo-secure-store', {configureAndroidBackup:false}],
    ['expo-notifications', {defaultChannel: 'matches', enableRemoteNotifications: iosPushEnabled,
      mode: process.env.BUILDPLAY_APNS_ENVIRONMENT === 'development' ? 'development' : 'production'}], './plugins/withPortalNative'],
  extra: { apiUrl: process.env.EXPO_PUBLIC_API_URL || 'https://buildplay.fun',
    ...(projectId ? {eas: {projectId}} : {}),
    playGames,
    nativePushConfigured: {android: Boolean(projectId && googleServicesFile), ios: iosPushEnabled}},
};
export default config;
