const runtimeConfig = window.APP_CONFIG ?? {};

export const config = {
  apiBaseUrl: String(runtimeConfig.apiBaseUrl ?? "").replace(/\/+$/, ""),
  userPoolId: String(runtimeConfig.userPoolId ?? ""),
  userPoolClientId: String(runtimeConfig.userPoolClientId ?? "")
};

export const isConfigured = Boolean(
  config.apiBaseUrl && config.userPoolId && config.userPoolClientId
);
