// 페이지를 다시 그려도 달력과 입력 중인 문장을 유지한다.
export default function ({parentElement, data, setTriggerValue}) {
  let frame = parentElement.querySelector("iframe");
  if (!frame) {
    frame = document.createElement("iframe");
    frame.title = "동네배움 서울 강좌 상담";
    frame.style.cssText = "display:block;border:0;width:100%;height:100dvh";
    frame.onload = () => {
      frame.contentWindow.connectQuestion(sendEntry);
      if (data.history) {
        frame.contentWindow.connectHistory(entry => sendEntry(entry).then(reply => reply.turns));
      }
    };
    frame.srcdoc = data.page;
    parentElement.appendChild(frame);
  }
  frame.sendRequest = setTriggerValue;

  function sendEntry(entry) {
    // 기록 저장과 질문이 같은 화면 연결을 사용하므로 요청을 차례대로 보낸다.
    const send = () => new Promise((resolve, reject) => {
      const id = crypto.randomUUID();
      const timer = setTimeout(() => {
        frame.pending = null;
        reject(new Error("요청 시간이 초과됐어요. 다시 시도해 주세요."));
      }, entry.operation === "ask" ? 120000 : 30000);
      frame.pending = {id, resolve, reject, timer};
      frame.sendRequest("request", {id, entry});
    });
    const request = (frame.queue || Promise.resolve()).then(send, send);
    frame.queue = request;
    return request;
  }

  const pending = frame.pending;
  if (pending && data.reply?.id === pending.id) {
    clearTimeout(pending.timer);
    frame.pending = null;
    if (data.reply.error) pending.reject(new Error(data.reply.error));
    else pending.resolve(data.reply);
  }
}
