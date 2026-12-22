import { useEffect } from "react";
import { AGENT, type AgentId, type TeamMember } from "./api";
import { Face, Fault, useData, Who } from "./ui";

export default function Team({ focus }: { focus?: AgentId }) {
  const { data, error } = useData<TeamMember[]>("/team", 5000);
  useEffect(() => { if (data && focus) document.getElementById(`bot-${focus}`)?.scrollIntoView({ block: "center" }); }, [!!data, focus]);
  return (
    <>
      <h1 className="hand">Đội ngũ</h1>
      <Fault>{error?.message}</Fault>
      <ul className="team">
        {data?.map((m) => (
          <li key={m.id} id={`bot-${m.id}`} className={focus === m.id ? "focus" : ""}>
            <Face id={m.id} />
            <div>
              <h2><Who id={m.id} /> <small>{m.vai}, {AGENT[m.id].noi}</small></h2>
              <p>{m.viec}</p>
              <p className="muted">{m.buoc_xong ? `Đã xong ${m.buoc_xong} bước việc, ${m.luot_ai} lượt AI.` : "Chưa nhận việc nào."}</p>
              {m.gan_day.length > 0 && <ul className="recent">{m.gan_day.map((r, i) => <li key={i}><a href={`#/viec/${r.job_id}`}>{r.title}</a><span>{r.summary}</span></li>)}</ul>}
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}
