import { API_BASE } from './constants';
import { supabase } from './supabase';

/**
 * Thin wrapper around fetch that:
 * 1. Prepends the API base URL
 * 2. Attaches Authorization header from Supabase session
 * 3. Handles JSON parsing
 * 4. Returns { data, error } consistently
 */
async function getAuthHeaders() {
  const { data: { session } } = await supabase.auth.getSession();
  const headers = {};
  if (session?.access_token) {
    headers['Authorization'] = `Bearer ${session.access_token}`;
  }
  return headers;
}

export async function api(endpoint, options = {}) {
  const {
    method = 'GET',
    body,
    headers: customHeaders = {},
    isFormData = false,
  } = options;

  const authHeaders = await getAuthHeaders();

  const headers = {
    ...authHeaders,
    ...customHeaders,
  };

  // Don't set Content-Type for FormData — browser sets it with boundary
  if (!isFormData) {
    headers['Content-Type'] = 'application/json';
  }

  const config = {
    method,
    headers,
  };

  if (body) {
    config.body = isFormData ? body : JSON.stringify(body);
  }

  try {
    const response = await fetch(`${API_BASE}${endpoint}`, config);

    // Handle 204 No Content
    if (response.status === 204) {
      return { data: null, error: null };
    }

    const data = await response.json();

    if (!response.ok) {
      return {
        data: null,
        error: data.error || data.detail || data.errors || 'Something went wrong',
        status: response.status,
      };
    }

    return { data, error: null };
  } catch (err) {
    return {
      data: null,
      error: 'Network error. Please check your connection.',
      status: 0,
    };
  }
}

// Convenience methods
export const apiGet = (endpoint) => api(endpoint, { method: 'GET' });
export const apiPost = (endpoint, body) => api(endpoint, { method: 'POST', body });
export const apiPatch = (endpoint, body) => api(endpoint, { method: 'PATCH', body });
export const apiPatchForm = (endpoint, formData) =>
  api(endpoint, { method: 'PATCH', body: formData, isFormData: true });
