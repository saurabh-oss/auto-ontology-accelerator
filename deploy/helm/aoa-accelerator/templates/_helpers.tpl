{{/* Names */}}
{{- define "aoa.fullname" -}}
{{- if .Values.fullnameOverride -}}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" -}}
{{- else if contains "aoa" .Release.Name -}}
{{- .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- else -}}
{{- printf "%s-aoa" .Release.Name | trunc 63 | trimSuffix "-" -}}
{{- end -}}
{{- end -}}

{{- define "aoa.labels" -}}
app.kubernetes.io/name: aoa-accelerator
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ printf "%s-%s" .Chart.Name .Chart.Version }}
{{- end -}}

{{/* Labels a component's pods carry, and that NetworkPolicies select. Call with (dict "root" . "component" "gateway"). */}}
{{- define "aoa.selector" -}}
app.kubernetes.io/name: aoa-accelerator
app.kubernetes.io/instance: {{ .root.Release.Name }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "aoa.componentLabels" -}}
{{ include "aoa.labels" .root }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{/* Upstream's pods, by its release name and one of its components. */}}
{{- define "aoa.upstreamSelector" -}}
app.kubernetes.io/name: auto-ontology
app.kubernetes.io/instance: {{ .root.Values.upstream.release }}
app.kubernetes.io/component: {{ .component }}
{{- end -}}

{{- define "aoa.upstreamSecret" -}}
{{ .Values.upstream.release }}-secrets
{{- end -}}

{{- define "aoa.secretName" -}}
{{- .Values.secrets.existingSecret | default (printf "%s-secrets" (include "aoa.fullname" .)) -}}
{{- end -}}

{{- define "aoa.tokensSecret" -}}{{ include "aoa.fullname" . }}-tokens{{- end -}}
{{- define "aoa.credentialsSecret" -}}{{ include "aoa.fullname" . }}-agent-credentials{{- end -}}
{{- define "aoa.registrySecret" -}}{{ include "aoa.fullname" . }}-registry{{- end -}}

{{/* An image reference: digest when given, else tag, else the chart's appVersion. Call with (dict "image" .Values.images.gateway "root" .). */}}
{{- define "aoa.image" -}}
{{- $i := .image -}}
{{- if $i.digest -}}
{{ $i.repository }}{{ if $i.tag }}:{{ $i.tag }}{{ end }}@{{ $i.digest }}
{{- else -}}
{{ $i.repository }}:{{ $i.tag | default .root.Chart.AppVersion }}
{{- end -}}
{{- end -}}

{{/* OpenTelemetry settings, when an OTLP endpoint is named. Call with (dict "root" . "service" "aoa-gateway"). */}}
{{- define "aoa.otelEnv" -}}
{{- $o := .root.Values.observability -}}
{{- if $o.otlpEndpoint -}}
- {name: OTEL_EXPORTER_OTLP_ENDPOINT, value: {{ $o.otlpEndpoint | quote }}}
- {name: OTEL_SERVICE_NAME, value: {{ .service | quote }}}
{{- if $o.resourceAttributes }}
- {name: OTEL_RESOURCE_ATTRIBUTES, value: {{ $o.resourceAttributes | quote }}}
{{- end }}
{{- if $o.headersSecret.name }}
- name: OTEL_EXPORTER_OTLP_HEADERS
  valueFrom: {secretKeyRef: {name: {{ $o.headersSecret.name | quote }}, key: {{ $o.headersSecret.key | default "headers" | quote }}}}
{{- end }}
{{- end }}
{{- end -}}

{{- define "aoa.imagePullSecrets" -}}
{{- with .Values.imagePullSecrets }}
imagePullSecrets:
{{ toYaml . }}
{{- end }}
{{- end -}}

{{/* Pod-level hardening. Call with (dict "uid" 10001). */}}
{{- define "aoa.podSecurity" -}}
securityContext:
  runAsNonRoot: true
  runAsUser: {{ .uid }}
  runAsGroup: {{ .uid }}
  seccompProfile:
    type: RuntimeDefault
{{- end -}}

{{/* Container-level hardening: read-only root, no privilege, no capabilities. */}}
{{- define "aoa.containerSecurity" -}}
securityContext:
  allowPrivilegeEscalation: false
  readOnlyRootFilesystem: true
  capabilities:
    drop: [ALL]
{{- end -}}

{{/* Content ConfigMaps, mounted under /content. Call with (dict "root" . "parts" (list "policies" ...)). */}}
{{- define "aoa.contentVolumes" -}}
{{- range .parts }}
- name: content-{{ . }}
  configMap:
    name: {{ $.root.Values.content.configMapPrefix }}-{{ . }}
{{- end }}
{{- end -}}

{{- define "aoa.contentMounts" -}}
{{- range .parts }}
{{- if eq . "sources" }}
- name: content-sources
  mountPath: /content/sources.yaml
  subPath: sources.yaml
  readOnly: true
{{- else }}
- name: content-{{ . }}
  mountPath: /content/{{ . }}
  readOnly: true
{{- end }}
{{- end }}
{{- end -}}

{{/* Waits for upstream's Postgres before a Job talks to it. */}}
{{- define "aoa.waitForPostgres" -}}
- name: wait-for-postgres
  image: {{ include "aoa.image" (dict "image" .Values.images.postgres "root" .) }}
  imagePullPolicy: {{ .Values.imagePullPolicy }}
  command: ["sh", "-c", "until pg_isready -h {{ .Values.upstream.postgresHost }} -p {{ .Values.upstream.postgresPort }} -q; do echo waiting for postgres; sleep 2; done"]
  {{- include "aoa.containerSecurity" . | nindent 2 }}
  resources:
    requests: {cpu: 10m, memory: 16Mi}
    limits: {memory: 64Mi}
{{- end -}}
