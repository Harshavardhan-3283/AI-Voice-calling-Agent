export type CodeLanguageId =
  | 'html'
  | 'embed'
  | 'js'
  | 'react'
  | 'nodejs'
  | 'python'
  | 'php'
  | 'go'
  | 'java'
  | 'csharp'
  | 'ruby'
  | 'curl';

export interface SnippetOptions {
  baseUrl: string;
  apiKey: string;
  projectId?: string;
  language?: string;
  platformSource?: string;
}

export interface LanguageSnippetMeta {
  id: CodeLanguageId;
  label: string;
  runtime: 'browser' | 'server' | 'any';
  recommendedKey: string;
  description: string;
  code: string;
}

function cleanBaseUrl(url: string): string {
  return (url || '').trim().replace(/\/+$/, '');
}

function buildPayloadObject(opts: SnippetOptions): Record<string, unknown> {
  const payload: Record<string, unknown> = {
    name: 'Ravi Kumar',
    phone: '+919848012345',
    email: 'ravi@example.com',
    requirement: '3BHK East facing apartment',
    budget: '85 lakh',
    consent_given: true,
    consent_text: 'I agree to receive a call from the AI voice agent regarding property details.',
  };
  if (opts.projectId) {
    payload.project_id = opts.projectId;
  }
  if (opts.language) {
    payload.preferred_language = opts.language;
  }
  if (opts.platformSource) {
    payload.platform_source = opts.platformSource;
  }
  return payload;
}

export function buildAllLanguageSnippets(opts: SnippetOptions): LanguageSnippetMeta[] {
  const base = cleanBaseUrl(opts.baseUrl) || 'http://localhost:8000';
  const endpoint = `${base}/api/v1/public/leads`;
  const key = opts.apiKey.trim() || 'YOUR_API_KEY';
  const pubKey =
    opts.apiKey.trim().startsWith('plk_live_')
      ? 'YOUR_PUBLISHABLE_KEY_plk_pub_xxx'
      : key === 'YOUR_API_KEY'
        ? 'YOUR_PUBLISHABLE_KEY'
        : key;
  const secKey =
    opts.apiKey.trim().startsWith('plk_pub_')
      ? 'YOUR_SECRET_KEY_plk_live_xxx'
      : key === 'YOUR_API_KEY'
        ? 'YOUR_SECRET_KEY'
        : key;

  const payload = buildPayloadObject(opts);
  const prettyJson = JSON.stringify(payload, null, 2);
  const compactJson = JSON.stringify(payload);
  const projectAttr = opts.projectId ? `\n  data-project-id="${opts.projectId}"` : '';
  const langAttr = opts.language || 'te';

  return [
    {
      id: 'html',
      label: 'HTML Form',
      runtime: 'browser',
      recommendedKey: 'Publishable Key (plk_pub_)',
      description: 'Plain HTML form + inline script that submits cleanly via fetch without navigating away.',
      code: `<!-- Direct HTML Lead Form -> AI Voice Agent -->
<form id="va-lead-form">
  <input type="text" name="hp" value="" style="display:none !important;" tabindex="-1" autocomplete="off" />

  <label>Full Name *</label>
  <input type="text" name="name" required placeholder="Ravi Kumar" />

  <label>Mobile Number *</label>
  <input type="tel" name="phone" required placeholder="+91 98480 12345" />

  <label>Email</label>
  <input type="email" name="email" placeholder="ravi@example.com" />

  <label>Requirement</label>
  <input type="text" name="requirement" placeholder="2BHK / 3BHK" />

  <label>
    <input type="checkbox" name="consent_given" value="true" required checked />
    I agree to receive a call from the AI voice agent regarding property details.
  </label>

  <button type="submit">Request Instant Callback</button>
  <div id="va-lead-status" style="margin-top:8px;font-size:13px;"></div>
</form>
<script>
document.getElementById('va-lead-form').addEventListener('submit', async function (e) {
  e.preventDefault();
  var fd = new FormData(e.target);
  var res = await fetch(${JSON.stringify(endpoint)}, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Api-Key': ${JSON.stringify(pubKey)} },
    body: JSON.stringify({
      name: fd.get('name'),
      phone: fd.get('phone'),
      email: fd.get('email') || undefined,
      requirement: fd.get('requirement') || undefined,
      platform_source: ${JSON.stringify(opts.platformSource || 'Website HTML Form')},
      ${opts.projectId ? `project_id: ${JSON.stringify(opts.projectId)},` : ''}
      ${opts.language ? `preferred_language: ${JSON.stringify(opts.language)},` : ''}
      hp: fd.get('hp') || '',
      consent_given: !!fd.get('consent_given'),
      consent_text: 'I agree to receive a call from the AI voice agent regarding property details.'
    })
  });
  var data = await res.json();
  document.getElementById('va-lead-status').textContent = res.ok ? 'Callback scheduled!' : (data.detail || 'Submission failed');
});
</script>`,
    },
    {
      id: 'embed',
      label: 'Embed Widget',
      runtime: 'browser',
      recommendedKey: 'Publishable Key (plk_pub_)',
      description: 'Drop-in script that intercepts form submits via AJAX, validates Indian mobiles, and shows inline status.',
      code: `<!-- 1. Add this script tag on your website -->
<script
  src="${base}/embed/lead-form.js"
  data-api-key="${pubKey}"
  data-api-url="${base}"
  data-lang="${langAttr}"${projectAttr}
  defer>
</script>

<!-- 2. Mark your form with data-lead-form -->
<form data-lead-form>
  <input type="text" name="name" required placeholder="Your Name" />
  <input type="tel" name="phone" required placeholder="+91 98480 12345" />
  <input type="email" name="email" placeholder="Email (optional)" />
  <input type="text" name="requirement" placeholder="3BHK East facing" />
  <label>
    <input type="checkbox" name="consent_given" required checked />
    I agree to be contacted by the AI voice agent.
  </label>
  <button type="submit">Submit</button>
</form>`,
    },
    {
      id: 'js',
      label: 'JavaScript',
      runtime: 'browser',
      recommendedKey: 'Publishable Key (plk_pub_)',
      description: 'Browser Fetch API integration for custom landing pages, Webflow, Framer, or WordPress.',
      code: `// Browser / Frontend JavaScript (use a Publishable key: plk_pub_...)
const form = document.querySelector('#lead-form');

form.addEventListener('submit', async (event) => {
  event.preventDefault();
  const formData = new FormData(form);

  const payload = {
    name: String(formData.get('name') || ''),
    phone: String(formData.get('phone') || ''),
    email: String(formData.get('email') || ''),
    requirement: String(formData.get('requirement') || ''),
    ${opts.projectId ? `project_id: '${opts.projectId}',\n    ` : ''}${opts.language ? `preferred_language: '${opts.language}',\n    ` : ''}platform_source: '${opts.platformSource || 'Website JS'}',
    consent_given: true,
    consent_text: 'I agree to receive a call from the AI voice agent.',
  };

  const response = await fetch('${endpoint}', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Key': '${pubKey}',
      'Idempotency-Key': 'web-' + Date.now() + '-' + Math.random().toString(36).slice(2, 8),
    },
    body: JSON.stringify(payload),
  });

  const result = await response.json();
  if (!response.ok) {
    throw new Error(result.detail || 'Lead submission failed');
  }
  console.log('Lead ID:', result.lead_id, 'AI Call Status:', result.call?.status);
});`,
    },
    {
      id: 'react',
      label: 'TypeScript / React',
      runtime: 'browser',
      recommendedKey: 'Publishable Key (plk_pub_)',
      description: 'Typed React / Next.js form submit handler ready for TypeScript web apps.',
      code: `import React, { useState } from 'react';

interface LeadSubmitResponse {
  lead_id: string;
  status: string;
  call: { status: string; delay_seconds?: number; scheduled_for?: string };
}

export function LeadCaptureForm() {
  const [status, setStatus] = useState<string>('');

  async function handleSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);

    const res = await fetch('${endpoint}', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Api-Key': '${pubKey}',
        'Idempotency-Key': crypto.randomUUID(),
      },
      body: JSON.stringify({
        name: fd.get('name'),
        phone: fd.get('phone'),
        email: fd.get('email'),
        requirement: fd.get('requirement'),
        ${opts.projectId ? `project_id: '${opts.projectId}',\n        ` : ''}${opts.language ? `preferred_language: '${opts.language}',\n        ` : ''}platform_source: 'React Web App',
        consent_given: Boolean(fd.get('consent_given')),
        consent_text: 'I agree to receive a call from the AI voice agent.',
      }),
    });

    const data: LeadSubmitResponse = await res.json();
    if (!res.ok) throw new Error((data as unknown as { detail?: string }).detail || 'Failed');
    setStatus(\`Submitted! Call status: \${data.call.status}\`);
  }

  return (
    <form onSubmit={handleSubmit}>
      <input name="name" required placeholder="Full name" />
      <input name="phone" required placeholder="+91 98480 12345" />
      <input name="requirement" placeholder="3BHK / Budget" />
      <label>
        <input type="checkbox" name="consent_given" defaultChecked required />
        I consent to an AI voice callback
      </label>
      <button type="submit">Submit</button>
      {status && <p>{status}</p>}
    </form>
  );
}`,
    },
    {
      id: 'nodejs',
      label: 'Node.js',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Server-side Node 18+ integration (Express, Next.js API Route, NestJS, or webhook bridge).',
      code: `// Node.js 18+ (server-side only — store API key in process.env)
import crypto from 'node:crypto';

export async function submitLeadToVoiceAgent(lead) {
  const response = await fetch('${endpoint}', {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'X-Api-Key': process.env.VOICE_CRM_API_KEY || '${secKey}',
      'Idempotency-Key': crypto.randomUUID(),
    },
    body: JSON.stringify({
      name: lead.name,
      phone: lead.phone,
      email: lead.email,
      requirement: lead.requirement,
      budget: lead.budget,
      ${opts.projectId ? `project_id: '${opts.projectId}',\n      ` : ''}${opts.language ? `preferred_language: '${opts.language}',\n      ` : ''}platform_source: lead.source || 'Node.js Backend',
      consent_given: true,
      consent_text: 'I agree to receive a call from the AI voice agent.',
    }),
  });

  const data = await response.json();
  if (!response.ok) {
    throw new Error(data.detail || \`CRM error \${response.status}\`);
  }
  return data; // { lead_id, status, call: { status: "QUEUED", ... } }
}`,
    },
    {
      id: 'python',
      label: 'Python',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Python integration using requests (Django, FastAPI, Flask, or automation scripts).',
      code: `# Python 3.9+ (pip install requests)
import os
import uuid
import requests

URL = "${endpoint}"
API_KEY = os.getenv("VOICE_CRM_API_KEY", "${secKey}")

payload = ${prettyJson
  .replace(/:\s*true([,\n\r}])/g, ': True$1')
  .replace(/:\s*false([,\n\r}])/g, ': False$1')
  .replace(/:\s*null([,\n\r}])/g, ': None$1')}

response = requests.post(
    URL,
    headers={
        "Content-Type": "application/json",
        "X-Api-Key": API_KEY,
        "Idempotency-Key": str(uuid.uuid4()),
    },
    json=payload,
    timeout=10,
)
response.raise_for_status()
data = response.json()
print("Lead ID:", data["lead_id"], "| AI Call:", data["call"]["status"])`,
    },
    {
      id: 'php',
      label: 'PHP',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Server-side PHP cURL integration for WordPress, Laravel, or custom PHP contact handlers.',
      code: `<?php
// Server-side PHP (use a Secret key: plk_live_...)
$apiKey = getenv('VOICE_CRM_API_KEY') ?: '${secKey}';

$payload = [
    'name' => $_POST['name'] ?? 'Ravi Kumar',
    'phone' => $_POST['phone'] ?? '+919848012345',
    'email' => $_POST['email'] ?? 'ravi@example.com',
    'requirement' => $_POST['requirement'] ?? '3BHK, east facing',
    ${opts.projectId ? `'project_id' => '${opts.projectId}',\n    ` : ''}${opts.language ? `'preferred_language' => '${opts.language}',\n    ` : ''}'platform_source' => 'PHP Website',
    'consent_given' => true,
    'consent_text' => 'I agree to receive a call from the AI voice agent.',
];

$ch = curl_init('${endpoint}');
curl_setopt_array($ch, [
    CURLOPT_POST => true,
    CURLOPT_RETURNTRANSFER => true,
    CURLOPT_TIMEOUT => 10,
    CURLOPT_HTTPHEADER => [
        'Content-Type: application/json',
        'X-Api-Key: ' . $apiKey,
        'Idempotency-Key: php-' . uniqid('', true),
    ],
    CURLOPT_POSTFIELDS => json_encode($payload),
]);

$raw = curl_exec($ch);
$status = curl_getinfo($ch, CURLINFO_HTTP_CODE);
curl_close($ch);

$result = json_decode($raw, true);
// HTTP 201 => Lead created; $result['call']['status'] === 'QUEUED' when auto-call is on`,
    },
    {
      id: 'go',
      label: 'Go',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Standard-library Go net/http client for microservices and webhook consumers.',
      code: `package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"time"
)

func main() {
	apiKey := os.Getenv("VOICE_CRM_API_KEY")
	if apiKey == "" {
		apiKey = "${secKey}"
	}

	payload := map[string]any{
		"name":            "Ravi Kumar",
		"phone":           "+919848012345",
		"email":           "ravi@example.com",
		"requirement":     "3BHK East facing",
		${opts.projectId ? `"project_id":      "${opts.projectId}",\n\t\t` : ''}${opts.language ? `"preferred_language": "${opts.language}",\n\t\t` : ''}"platform_source": "Go Service",
		"consent_given":   true,
		"consent_text":    "I agree to receive a call from the AI voice agent.",
	}
	body, _ := json.Marshal(payload)

	req, _ := http.NewRequest(http.MethodPost, "${endpoint}", bytes.NewReader(body))
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("X-Api-Key", apiKey)
	req.Header.Set("Idempotency-Key", fmt.Sprintf("go-%d", time.Now().UnixNano()))

	client := &http.Client{Timeout: 10 * time.Second}
	resp, err := client.Do(req)
	if err != nil {
		panic(err)
	}
	defer resp.Body.Close()

	respBytes, _ := io.ReadAll(resp.Body)
	fmt.Printf("Status %d: %s\\n", resp.StatusCode, string(respBytes))
}`,
    },
    {
      id: 'java',
      label: 'Java',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Java 11+ standard HttpClient example for Spring Boot or enterprise CRM connectors.',
      code: `import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.util.UUID;

public class VoiceAgentLeadClient {
    public static void main(String[] args) throws Exception {
        String apiKey = System.getenv("VOICE_CRM_API_KEY");
        if (apiKey == null || apiKey.isBlank()) {
            apiKey = "${secKey}";
        }

        String json = ${JSON.stringify(prettyJson)};

        HttpClient client = HttpClient.newHttpClient();
        HttpRequest request = HttpRequest.newBuilder()
            .uri(URI.create("${endpoint}"))
            .header("Content-Type", "application/json")
            .header("X-Api-Key", apiKey)
            .header("Idempotency-Key", UUID.randomUUID().toString())
            .POST(HttpRequest.BodyPublishers.ofString(json))
            .build();

        HttpResponse<String> response = client.send(request, HttpResponse.BodyHandlers.ofString());
        System.out.println("HTTP " + response.statusCode() + ": " + response.body());
    }
}`,
    },
    {
      id: 'csharp',
      label: 'C# / .NET',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: '.NET 8+ HttpClient snippet for ASP.NET Core backends or background sync jobs.',
      code: `using System;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Threading.Tasks;

var apiKey = Environment.GetEnvironmentVariable("VOICE_CRM_API_KEY") ?? "${secKey}";

var payload = new
{
    name = "Ravi Kumar",
    phone = "+919848012345",
    email = "ravi@example.com",
    requirement = "3BHK East facing",
    ${opts.projectId ? `project_id = "${opts.projectId}",\n    ` : ''}${opts.language ? `preferred_language = "${opts.language}",\n    ` : ''}platform_source = "DotNet Backend",
    consent_given = true,
    consent_text = "I agree to receive a call from the AI voice agent."
};

using var client = new HttpClient();
using var request = new HttpRequestMessage(HttpMethod.Post, "${endpoint}");
request.Headers.Add("X-Api-Key", apiKey);
request.Headers.Add("Idempotency-Key", Guid.NewGuid().ToString());
request.Content = new StringContent(JsonSerializer.Serialize(payload), Encoding.UTF8, "application/json");

var response = await client.SendAsync(request);
var body = await response.Content.ReadAsStringAsync();
Console.WriteLine($"HTTP {(int)response.StatusCode}: {body}");`,
    },
    {
      id: 'ruby',
      label: 'Ruby',
      runtime: 'server',
      recommendedKey: 'Secret Key (plk_live_)',
      description: 'Ruby Net::HTTP integration for Rails webhooks and backend workers.',
      code: `require 'net/http'
require 'json'
require 'securerandom'

uri = URI('${endpoint}')
http = Net::HTTP.new(uri.host, uri.port)
http.use_ssl = (uri.scheme == 'https')

request = Net::HTTP::Post.new(uri.request_uri)
request['Content-Type'] = 'application/json'
request['X-Api-Key'] = ENV.fetch('VOICE_CRM_API_KEY', '${secKey}')
request['Idempotency-Key'] = SecureRandom.uuid
request.body = <<~JSON
${prettyJson}
JSON

response = http.request(request)
puts "HTTP #{response.code}: #{response.body}"`,
    },
    {
      id: 'curl',
      label: 'cURL / Webhooks',
      runtime: 'any',
      recommendedKey: 'Secret or Publishable Key',
      description: 'Test from terminal or configure HTTP POST actions in Zapier, Make, n8n, Pabbly, or Meta/Google webhooks.',
      code: `curl -X POST "${endpoint}" \\
  -H "Content-Type: application/json" \\
  -H "X-Api-Key: ${key}" \\
  -H "Idempotency-Key: webhook-evt-1001" \\
  -d '${compactJson}'`,
    },
  ];
}
