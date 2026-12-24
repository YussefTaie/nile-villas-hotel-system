import { request } from '../../../shared/api/apiClient';

export interface OperatorSession {
  username: string;
}

export function getCurrentOperator(): Promise<OperatorSession> {
  return request<OperatorSession>('/auth/me', { skipAuthRedirect: true });
}

export function loginOperator(username: string, password: string): Promise<OperatorSession> {
  return request<OperatorSession>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
    skipAuthRedirect: true,
  });
}

export function logoutOperator(): Promise<{ detail: string }> {
  return request<{ detail: string }>('/auth/logout', {
    method: 'POST',
    skipAuthRedirect: true,
  });
}
