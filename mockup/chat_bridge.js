// 페이지를 다시 그려도 달력과 입력 중인 문장을 유지한다.
export default function ({parentElement, data, setTriggerValue}) {
  let frame = parentElement.querySelector("iframe");
  if (!frame) {
    frame = document.createElement("iframe");
    frame.title = "동네배움 서울 강좌 상담";
    frame.style.cssText = "display:block;border:0;width:100%;height:100dvh";
    frame.onload = () => frame.contentWindow.connectHistory(sendEntry);
    frame.srcdoc = data.page;
    parentElement.appendChild(frame);
  }
  frame.sendRequest = setTriggerValue;

  function sendEntry(entry) {
    const id = crypto.randomUUID();
    return new Promise((resolve, reject) => {
      if (frame.pending) {
        reject(new Error("이전 요청을 처리하고 있어요."));
        return;
      }
      const timer = setTimeout(() => {
        frame.pending = null;
        reject(new Error("요청 시간이 초과됐어요. 다시 시도해 주세요."));
      }, 30000);
      frame.pending = {id, resolve, reject, timer};
      frame.sendRequest("request", {id, entry});
    });
  }

  const pending = frame.pending;
  if (pending && data.reply?.id === pending.id) {
    clearTimeout(pending.timer);
    frame.pending = null;
    if (data.reply.error) pending.reject(new Error(data.reply.error));
    else pending.resolve(data.reply.turns);
  }
}
