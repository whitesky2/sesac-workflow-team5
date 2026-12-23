// 페이지를 다시 그려도 달력과 입력 중인 문장을 유지한다.
export default function ({parentElement, data, setTriggerValue}) {
  let frame = parentElement.querySelector("iframe");
  const isNew = !frame;
  if (!frame) {
    frame = document.createElement("iframe");
    frame.title = "동네배움 서울 강좌 상담";
    frame.style.cssText = "display:block;border:0;width:100%;height:100dvh";
  }
  // 화면 코드가 바뀌었을 때만 다시 불러오고 일반 응답에서는 입력 상태를 유지한다.
  if (frame.pageSignature !== data.page) {
    frame.onload = () => frame.contentWindow.connectHistory(sendEntry, data.historyEnabled);
    frame.pageSignature = data.page;
    frame.srcdoc = data.page;
  }
  frame.sendRequest = setTriggerValue;
  if (isNew) parentElement.appendChild(frame);

  function sendEntry(entry) {
    const send = () => new Promise((resolve, reject) => {
      const timer = setTimeout(() => {
        frame.pending = null;
        reject(new Error("요청 시간이 초과됐어요. 다시 시도해 주세요."));
      }, entry.operation === "chat" ? 120000 : 30000);
      frame.pending = {id:crypto.randomUUID(), resolve, reject, timer};
      frame.sendRequest("request", {id:frame.pending.id, entry});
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
