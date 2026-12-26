from pathlib import Path


path = Path("/app/backend/app/engine/dlna/device_server.py")
source = path.read_text(encoding="utf-8")

if "if buf.total_size <= 0 and not buf.download_complete:" not in source:
    old = """        try:
            await asyncio.wait_for(buf._headers_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        deadline = time.monotonic() + timeout
"""
    new = """        try:
            await asyncio.wait_for(buf._headers_event.wait(), timeout=timeout)
        except asyncio.TimeoutError:
            pass
        # 未知长度的流式音频（如 MA 群组流）没有可信总时长；
        # 用已缓冲的局部数据让 PyAV 估算会把几秒误判成整首歌时长，
        # 导致播放器在 10 秒左右主动“自然播完”。保持 0 表示未知。
        if buf.total_size <= 0 and not buf.download_complete:
            return 0.0
        deadline = time.monotonic() + timeout
"""
    if old not in source:
        raise SystemExit("probe_duration patch anchor not found")
    source = source.replace(old, new, 1)

old_memory = "self._max_buffer_memory = 200 * 1024 * 1024"
new_memory = "self._max_buffer_memory = 384 * 1024 * 1024"
if old_memory in source:
    source = source.replace(old_memory, new_memory, 1)
elif new_memory not in source:
    raise SystemExit("buffer memory patch anchor not found")

path.write_text(source, encoding="utf-8")
