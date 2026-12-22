import { useState } from "react";
import { api } from "./api";
import { Face, Fault, useAction } from "./ui";

export default function Login({ setup, needsCode, done }: { setup: boolean; needsCode: boolean; done: () => void }) {
  const [f, setF] = useState({ username: "", password: "", again: "", setup_code: "" });
  const act = useAction();
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (setup && f.password !== f.again) return act.setError("Hai lần nhập mật khẩu chưa giống nhau.");
    act.run(async () => { await api(setup ? "/setup" : "/login", { body: { username: f.username, password: f.password, setup_code: f.setup_code } }); done(); });
  };
  return (
    <div className="login">
      <form className="label-card" onSubmit={submit}>
        <div className="faces">{(["tho", "meo", "mimi", "cao", "gau"] as const).map((id) => <Face key={id} id={id} />)}</div>
        <h1 className="hand">Mimi World</h1>
        <p>{setup ? "Tạo tài khoản đầu tiên. Chỉ người có tài khoản này mới vào được." : "Đăng nhập để giao việc cho cả đội."}</p>
        <label>Tên đăng nhập<input value={f.username} onChange={set("username")} autoComplete="username" required minLength={2} autoFocus /></label>
        <label>Mật khẩu<input type="password" value={f.password} onChange={set("password")} autoComplete={setup ? "new-password" : "current-password"} required minLength={8} /></label>
        {setup && <label>Nhập lại mật khẩu<input type="password" value={f.again} onChange={set("again")} autoComplete="new-password" required /></label>}
        {setup && <small>Ít nhất 8 ký tự. Web chưa có chức năng quên mật khẩu, hãy ghi lại ở nơi an toàn.</small>}
        {setup && needsCode && <label>Mã khởi tạo<input value={f.setup_code} onChange={set("setup_code")} required /><small>Là MIMI_SETUP_CODE bạn đặt trên máy chủ.</small></label>}
        <Fault>{act.error}</Fault>
        <button className="btn" disabled={act.busy}>{setup ? "Tạo tài khoản" : "Đăng nhập"}</button>
      </form>
    </div>
  );
}
