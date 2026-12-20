'use client';

import { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { supabase } from '@/lib/supabase';
import { apiGet, apiPost } from '@/lib/api';

const AuthContext = createContext({});
const PENDING_VERIFY_EMAIL_KEY = 'hirehub_pending_verify_email';

function getStoredPendingEmail() {
  if (typeof window === 'undefined') return null;
  return sessionStorage.getItem(PENDING_VERIFY_EMAIL_KEY);
}

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [session, setSession] = useState(null);
  const [pendingVerifyEmail, setPendingVerifyEmail] = useState(null);
  const [loading, setLoading] = useState(true);

  // Fetch Django profile
  const fetchProfile = useCallback(async () => {
    const { data, error } = await apiGet('/auth/me/');
    if (!error && data) {
      setUser(data);
    }
    return { data, error };
  }, []);

  // Initialize auth state
  useEffect(() => {
    const initAuth = async () => {
      const { data: { session: currentSession } } = await supabase.auth.getSession();
      setSession(currentSession);
      setPendingVerifyEmail(getStoredPendingEmail());

      if (currentSession) {
        await fetchProfile();
      }
      setLoading(false);
    };

    initAuth();

    // Listen for auth changes
    const { data: { subscription } } = supabase.auth.onAuthStateChange(
      (event, newSession) => {
        setSession(newSession);
        if (newSession) {
          // Defer fetchProfile to avoid Supabase auth lock deadlock
          setTimeout(() => {
            fetchProfile();
          }, 0);
        } else {
          setUser(null);
        }
      }
    );

    return () => subscription.unsubscribe();
  }, [fetchProfile]);

  // Sign up with email/password
  const signUp = async (email, password, fullName, phoneNumber) => {
    const normalizedEmail = email.trim().toLowerCase();
    const { data, error } = await apiPost('/auth/signup/', {
      email: normalizedEmail,
      password,
      full_name: fullName,
      phone_number: phoneNumber,
    });

    if (!error) {
      if (typeof window !== 'undefined') {
        sessionStorage.setItem(PENDING_VERIFY_EMAIL_KEY, normalizedEmail);
      }
      setPendingVerifyEmail(normalizedEmail);
      if (data?.access_token && data?.refresh_token) {
        await supabase.auth.setSession({
          access_token: data.access_token,
          refresh_token: data.refresh_token,
        });
      }
      if (data?.user) {
        setUser(data.user);
      }
    }

    return { data, error };
  };

  // Login with email/password
  const login = async (email, password) => {
    const { data, error } = await apiPost('/auth/login/', { email, password });

    if (!error && data) {
      await supabase.auth.setSession({
        access_token: data.access_token,
        refresh_token: data.refresh_token,
      });
      setUser(data.user);
    }

    return { data, error };
  };

  // Login with Google
  const loginWithGoogle = async () => {
    const { data, error } = await supabase.auth.signInWithOAuth({
      provider: 'google',
      options: {
        redirectTo: `${window.location.origin}/auth/callback`,
      },
    });
    return { data, error };
  };

  // Handle OAuth callback
  const handleOAuthCallback = async (accessToken) => {
    const { data, error } = await apiPost('/auth/oauth/callback/', {
      access_token: accessToken,
    });
    if (!error && data?.user) {
      setUser(data.user);
    }
    return { data, error };
  };

  // Verify OTP (email only)
  const verifyOtp = async (emailOtp, emailOverride) => {
    const email = emailOverride?.trim().toLowerCase() || user?.email || getStoredPendingEmail();
    const payload = { email_otp: emailOtp };
    if (email) payload.email = email;

    const result = await apiPost('/auth/verify-account/', payload);
    if (!result.error) {
      if (typeof window !== 'undefined') {
        sessionStorage.removeItem(PENDING_VERIFY_EMAIL_KEY);
      }
      setPendingVerifyEmail(null);
      setUser((prev) => (prev ? { ...prev, is_email_verified: true } : prev));
      const { data: { session: currentSession } } = await supabase.auth.getSession();
      if (currentSession) {
        await fetchProfile();
      }
    }
    return result;
  };

  // Resend OTP
  const resendOtp = async (type = 'email', emailOverride) => {
    const email = emailOverride?.trim().toLowerCase() || user?.email || getStoredPendingEmail();
    const payload = { type };
    if (email) payload.email = email;
    return apiPost('/auth/resend-otp/', payload);
  };

  // Logout
  const logout = async () => {
    try {
      await apiPost('/auth/logout/', {});
    } catch (e) {
      // Ignore — still sign out locally
    }
    await supabase.auth.signOut();
    setUser(null);
    setSession(null);
  };

  const value = {
    user,
    session,
    loading,
    pendingVerifyEmail,
    signUp,
    login,
    loginWithGoogle,
    handleOAuthCallback,
    verifyOtp,
    resendOtp,
    logout,
    fetchProfile,
    setUser,
    isAuthenticated: !!session && !!user,
    isPro: user?.role === 'pro',
    isVerified: !!user?.is_email_verified,
  };

  return (
    <AuthContext.Provider value={value}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
