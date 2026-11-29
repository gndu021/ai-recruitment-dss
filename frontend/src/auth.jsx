import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { getMe, login as apiLogin, setAuthToken } from "./api.js";
import { storage } from "./storage.js";

const AuthContext = createContext(null);
const TOKEN_KEY = "dss.token";

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [ready, setReady] = useState(false);
  const [expired, setExpired] = useState(false);

  const logout = useCallback((reason) => {
    setAuthToken(null);
    storage.set(TOKEN_KEY, null);
    setUser(null);
    setExpired(reason === "expired");
  }, []);

  // Restore a saved session; the role always comes from the server, never from storage.
  useEffect(() => {
    const token = storage.get(TOKEN_KEY);
    if (!token) { setReady(true); return; }
    setAuthToken(token);
    getMe().then(setUser).catch(() => logout()).finally(() => setReady(true));
  }, [logout]);

  useEffect(() => {
    const onExpired = () => logout("expired");
    window.addEventListener("auth:expired", onExpired);
    return () => window.removeEventListener("auth:expired", onExpired);
  }, [logout]);

  const login = useCallback(async (username, password) => {
    const res = await apiLogin(username, password);
    setAuthToken(res.access_token);
    storage.set(TOKEN_KEY, res.access_token);
    setExpired(false);
    setUser(res.user);
    return res.user;
  }, []);

  const value = useMemo(() => ({ user, ready, expired, login, logout }), [user, ready, expired, login, logout]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);

export function RequireAuth({ roles, children }) {
  const { user, ready } = useAuth();
  const location = useLocation();
  if (!ready) return null;
  if (!user) return <Navigate to="/login" replace state={{ from: location.pathname }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to="/" replace />;
  return children;
}
