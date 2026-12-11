import axios from "axios";
import { useEffect, useState } from "react";
export const api = axios.create({ baseURL: "/api" });
api.interceptors.request.use((config) => {
  const token = sessionStorage.getItem("minute.token");
  if (token) config.headers.Authorization = "Bearer " + token;
  return config;
});
api.interceptors.response.use(
  (r) => r.data,
  (error) => {
    if (
      error.response?.status === 401 &&
      sessionStorage.getItem("minute.token")
    ) {
      sessionStorage.removeItem("minute.token");
      window.dispatchEvent(new Event("minute:logout"));
    }
    const detail = error.response?.data?.detail;
    return Promise.reject(
      Error(
        Array.isArray(detail)
          ? detail.map((d) => d.msg).join(". ")
          : detail || error.message,
      ),
    );
  },
);
export function useResource(path, revision = 0) {
  const [result, set] = useState({ data: null, error: "", loading: true });
  useEffect(() => {
    let active = true;
    set((prev) => ({ ...prev, loading: true, error: "" }));
    api
      .get(path)
      .then((data) => {
        if (active) set({ path, data, error: "", loading: false });
      })
      .catch((e) => {
        if (active) set({ path, data: null, error: e.message, loading: false });
      });
    return () => {
      active = false;
    };
  }, [path, revision]);
  return result.path === path
    ? result
    : { data: null, error: "", loading: true };
}
export function time(s = 0) {
  const n = Math.floor(s);
  return (
    Math.floor(n / 60)
      .toString()
      .padStart(2, "0") +
    ":" +
    (n % 60).toString().padStart(2, "0")
  );
}
export function date(s) {
  return new Date(
    s + (/Z$|[+-]\d\d:\d\d$/.test(s) ? "" : "Z"),
  ).toLocaleDateString(undefined, {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}
export const session = () => sessionStorage.getItem("minute.token");
