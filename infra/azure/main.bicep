// CreatorPulse on Azure Container Apps.
// Resources: Log Analytics, ACR, user-assigned identity (AcrPull), PostgreSQL Flexible Server,
// Container Apps environment, and three apps: api (internal ingress), worker (scheduler), web (public).
targetScope = 'resourceGroup'

@description('Azure region for all resources.')
param location string = resourceGroup().location

@description('Short prefix used for resource names.')
@minLength(3)
@maxLength(12)
param namePrefix string = 'creatorpulse'

@description('Globally unique Azure Container Registry name (alphanumeric).')
param acrName string

@description('Container image tag to deploy (e.g. the git SHA).')
param imageTag string = 'latest'

@description('Set to false on the first run to provision shared infrastructure before images are pushed.')
param deployApps bool = true

@description('PostgreSQL administrator login.')
param postgresAdminLogin string = 'creatorpulse'

@secure()
@description('PostgreSQL administrator password.')
param postgresAdminPassword string

@secure()
@description('JWT signing secret (>= 32 chars).')
param jwtSecretKey string

@secure()
@description('Comma-separated Fernet keys for OAuth token encryption.')
param tokenEncryptionKeys string

@secure()
param openaiApiKey string = ''
param openaiModel string = 'gpt-4o-mini'
param googleClientId string = ''
@secure()
param googleClientSecret string = ''
param metaAppId string = ''
@secure()
param metaAppSecret string = ''
param smtpHost string = ''
param smtpPort string = '587'
param smtpUsername string = ''
@secure()
param smtpPassword string = ''
param alertFromEmail string = 'alerts@creatorpulse.app'

var tags = { app: 'creatorpulse' }
var apiAppName = '${namePrefix}-api'
var workerAppName = '${namePrefix}-worker'
var webAppName = '${namePrefix}-web'
var acrPullRoleId = subscriptionResourceId('Microsoft.Authorization/roleDefinitions', '7f951dda-4ed3-4680-a7ca-43fe172d538d')

resource logs 'Microsoft.OperationalInsights/workspaces@2023-09-01' = {
  name: '${namePrefix}-logs'
  location: location
  tags: tags
  properties: {
    sku: { name: 'PerGB2018' }
    retentionInDays: 30
  }
}

resource acr 'Microsoft.ContainerRegistry/registries@2023-07-01' = {
  name: acrName
  location: location
  tags: tags
  sku: { name: 'Basic' }
  properties: { adminUserEnabled: false }
}

resource identity 'Microsoft.ManagedIdentity/userAssignedIdentities@2023-01-31' = {
  name: '${namePrefix}-identity'
  location: location
  tags: tags
}

resource acrPull 'Microsoft.Authorization/roleAssignments@2022-04-01' = {
  name: guid(acr.id, identity.id, acrPullRoleId)
  scope: acr
  properties: {
    roleDefinitionId: acrPullRoleId
    principalId: identity.properties.principalId
    principalType: 'ServicePrincipal'
  }
}

resource postgres 'Microsoft.DBforPostgreSQL/flexibleServers@2024-08-01' = {
  name: '${namePrefix}-pg-${uniqueString(resourceGroup().id)}'
  location: location
  tags: tags
  sku: { name: 'Standard_B1ms', tier: 'Burstable' }
  properties: {
    version: '16'
    administratorLogin: postgresAdminLogin
    administratorLoginPassword: postgresAdminPassword
    storage: { storageSizeGB: 32, autoGrow: 'Enabled' }
    backup: { backupRetentionDays: 7, geoRedundantBackup: 'Disabled' }
    highAvailability: { mode: 'Disabled' }
    network: { publicNetworkAccess: 'Enabled' }
  }
}

resource postgresDb 'Microsoft.DBforPostgreSQL/flexibleServers/databases@2024-08-01' = {
  parent: postgres
  name: 'creatorpulse'
  properties: { charset: 'UTF8', collation: 'en_US.utf8' }
}

// Allows traffic from Azure services (Container Apps). For stricter isolation, use VNet integration.
resource postgresAzureAccess 'Microsoft.DBforPostgreSQL/flexibleServers/firewallRules@2024-08-01' = {
  parent: postgres
  name: 'AllowAzureServices'
  properties: { startIpAddress: '0.0.0.0', endIpAddress: '0.0.0.0' }
}

resource environment 'Microsoft.App/managedEnvironments@2024-03-01' = {
  name: '${namePrefix}-env'
  location: location
  tags: tags
  properties: {
    appLogsConfiguration: {
      destination: 'log-analytics'
      logAnalyticsConfiguration: {
        customerId: logs.properties.customerId
        sharedKey: logs.listKeys().primarySharedKey
      }
    }
  }
}

var webUrl = 'https://${webAppName}.${environment.properties.defaultDomain}'
var apiInternalUrl = 'https://${apiAppName}.internal.${environment.properties.defaultDomain}'
var databaseUrl = 'postgresql+psycopg://${postgresAdminLogin}:${uriComponent(postgresAdminPassword)}@${postgres.properties.fullyQualifiedDomainName}:5432/creatorpulse?sslmode=require'

var backendSecrets = concat(
  [
    { name: 'database-url', value: databaseUrl }
    { name: 'jwt-secret-key', value: jwtSecretKey }
    { name: 'token-encryption-keys', value: tokenEncryptionKeys }
  ],
  empty(openaiApiKey) ? [] : [{ name: 'openai-api-key', value: openaiApiKey }],
  empty(googleClientSecret) ? [] : [{ name: 'google-client-secret', value: googleClientSecret }],
  empty(metaAppSecret) ? [] : [{ name: 'meta-app-secret', value: metaAppSecret }],
  empty(smtpPassword) ? [] : [{ name: 'smtp-password', value: smtpPassword }]
)

var backendEnv = concat(
  [
    { name: 'ENVIRONMENT', value: 'production' }
    { name: 'LOG_JSON', value: 'true' }
    { name: 'DATABASE_URL', secretRef: 'database-url' }
    { name: 'JWT_SECRET_KEY', secretRef: 'jwt-secret-key' }
    { name: 'TOKEN_ENCRYPTION_KEYS', secretRef: 'token-encryption-keys' }
    { name: 'REFRESH_COOKIE_SECURE', value: 'true' }
    { name: 'PUBLIC_API_URL', value: webUrl }
    { name: 'FRONTEND_URL', value: webUrl }
    { name: 'CORS_ORIGINS', value: webUrl }
    { name: 'OPENAI_MODEL', value: openaiModel }
    { name: 'GOOGLE_CLIENT_ID', value: googleClientId }
    { name: 'META_APP_ID', value: metaAppId }
    { name: 'SMTP_HOST', value: smtpHost }
    { name: 'SMTP_PORT', value: smtpPort }
    { name: 'SMTP_USERNAME', value: smtpUsername }
    { name: 'ALERT_FROM_EMAIL', value: alertFromEmail }
  ],
  empty(openaiApiKey) ? [] : [{ name: 'OPENAI_API_KEY', secretRef: 'openai-api-key' }],
  empty(googleClientSecret) ? [] : [{ name: 'GOOGLE_CLIENT_SECRET', secretRef: 'google-client-secret' }],
  empty(metaAppSecret) ? [] : [{ name: 'META_APP_SECRET', secretRef: 'meta-app-secret' }],
  empty(smtpPassword) ? [] : [{ name: 'SMTP_PASSWORD', secretRef: 'smtp-password' }]
)

var registries = [
  { server: acr.properties.loginServer, identity: identity.id }
]

resource api 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: apiAppName
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [acrPull, postgresDb, postgresAzureAccess]
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: false, targetPort: 8000, transport: 'auto', allowInsecure: false }
      registries: registries
      secrets: backendSecrets
    }
    template: {
      containers: [
        {
          name: 'api'
          image: '${acr.properties.loginServer}/creatorpulse-api:${imageTag}'
          args: ['api']
          env: concat(backendEnv, [
            { name: 'RUN_MIGRATIONS', value: 'true' }
            { name: 'SCHEDULER_ENABLED', value: 'false' }
            { name: 'WEB_CONCURRENCY', value: '2' }
          ])
          resources: { cpu: json('0.5'), memory: '1Gi' }
          probes: [
            { type: 'Liveness', httpGet: { path: '/health', port: 8000 }, initialDelaySeconds: 10, periodSeconds: 30 }
            { type: 'Readiness', httpGet: { path: '/health/ready', port: 8000 }, initialDelaySeconds: 5, periodSeconds: 15 }
            { type: 'Startup', httpGet: { path: '/health', port: 8000 }, periodSeconds: 5, failureThreshold: 30 }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '50' } } }]
      }
    }
  }
}

// Single replica: APScheduler runs here. A Postgres advisory lock also prevents overlapping syncs.
resource worker 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: workerAppName
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [api]
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      registries: registries
      secrets: backendSecrets
    }
    template: {
      containers: [
        {
          name: 'worker'
          image: '${acr.properties.loginServer}/creatorpulse-api:${imageTag}'
          args: ['worker']
          env: backendEnv
          resources: { cpu: json('0.25'), memory: '0.5Gi' }
        }
      ]
      scale: { minReplicas: 1, maxReplicas: 1 }
    }
  }
}

resource web 'Microsoft.App/containerApps@2024-03-01' = if (deployApps) {
  name: webAppName
  location: location
  tags: tags
  identity: { type: 'UserAssigned', userAssignedIdentities: { '${identity.id}': {} } }
  dependsOn: [acrPull]
  properties: {
    managedEnvironmentId: environment.id
    configuration: {
      activeRevisionsMode: 'Single'
      ingress: { external: true, targetPort: 3000, transport: 'auto', allowInsecure: false }
      registries: registries
    }
    template: {
      containers: [
        {
          name: 'web'
          image: '${acr.properties.loginServer}/creatorpulse-web:${imageTag}'
          env: [{ name: 'BACKEND_URL', value: apiInternalUrl }]
          resources: { cpu: json('0.5'), memory: '1Gi' }
          probes: [
            { type: 'Liveness', httpGet: { path: '/login', port: 3000 }, initialDelaySeconds: 10, periodSeconds: 30 }
          ]
        }
      ]
      scale: {
        minReplicas: 1
        maxReplicas: 5
        rules: [{ name: 'http', http: { metadata: { concurrentRequests: '100' } } }]
      }
    }
  }
}

output acrLoginServer string = acr.properties.loginServer
output webUrl string = webUrl
output apiInternalUrl string = apiInternalUrl
output oauthRedirectBase string = '${webUrl}/api/v1/connections'
