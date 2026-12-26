import { useEffect, useState } from "react";
import { api } from "./api";
import { Deck, type Scene } from "./Slides";
import { Fault, go, useData } from "./ui";

interface Clip { ma: string; ten: string; y: string }
interface Lesson { bai: number; ten: string; canh: Clip[] }
interface Grade { lop: number; bai: Lesson[] }

/* Kho hoạt cảnh: slide có hiệu ứng dựng sẵn, chia theo lớp rồi theo bài. Đường dẫn #/hoat-canh/lớp/bài/mã */
export default function Animations({ route }: { route: string[] }) {
  const { data, error } = useData<Grade[]>("/hoat-canh");
  if (!data) return <Fault>{error?.message}</Fault>;
  const grade = data.find((g) => String(g.lop) === route[0]) ?? data[0];
  const lesson = grade.bai.find((b) => String(b.bai) === route[1]) ?? grade.bai[0];
  const clip = lesson.canh.find((c) => c.ma === route[2]) ?? lesson.canh[0];
  return (
    <>
      <h1 className="hand">Kho hoạt cảnh</h1>
      <p>Slide có hiệu ứng, cho học sinh thấy máy chạy từng dòng code. Mỗi hoạt cảnh là một slide, bấm tới đâu chạy tới đó. Làm slide đúng bài trong Kho thì MIMI tự chèn vào, muốn thêm hay bớt thì nhắn “thêm hoạt cảnh”, “bỏ hoạt cảnh”.</p>
      <div className="seg" role="group" aria-label="Lớp">{data.map((g) => <button key={g.lop} type="button" aria-pressed={g === grade} onClick={() => go(`/hoat-canh/${g.lop}`)}>Tin học {g.lop}</button>)}</div>
      <div className="clips-page">
        <nav aria-label="Bài học">{grade.bai.map((b) => <a key={b.bai} href={`#/hoat-canh/${grade.lop}/${b.bai}`} aria-current={b === lesson ? "page" : undefined}><b>Bài {b.bai}</b>{b.ten}</a>)}</nav>
        <section>
          <div className="row"><h2>Bài {lesson.bai}. {lesson.ten}</h2><a className="btn btn-soft" href={`/api/hoat-canh/tep/${grade.lop}/${lesson.bai}`} download>Tải cả bài (PowerPoint)</a></div>
          <div className="palettes" role="group" aria-label="Hoạt cảnh">{lesson.canh.map((c) => <button key={c.ma} type="button" aria-pressed={c === clip} onClick={() => go(`/hoat-canh/${grade.lop}/${lesson.bai}/${c.ma}`)}>{c.ten}</button>)}</div>
          <p>{clip.y}</p>
          <Player key={clip.ma} ma={clip.ma} file={`/api/hoat-canh/tep/${grade.lop}/${lesson.bai}?ma=${clip.ma}`} />
        </section>
      </div>
    </>
  );
}

function Player({ ma, file }: { ma: string; file: string }) {
  const [scene, setScene] = useState<Scene | null>(null);
  const [trouble, setTrouble] = useState("");
  useEffect(() => {
    let on = true;
    api<Scene>(`/hoat-canh/${ma}`).then((s) => { if (on) setScene(s); }, (e) => { if (on) setTrouble(e.message); });
    return () => { on = false; };
  }, [ma]);
  if (trouble) return <Fault>{trouble}</Fault>;
  if (!scene) return <p className="muted">Đang mở hoạt cảnh…</p>;
  return <Deck scenes={[scene]} extra={<a className="btn btn-soft" href={file} download>Tải hoạt cảnh này</a>} />;
}
