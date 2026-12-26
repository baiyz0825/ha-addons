from pathlib import Path


path = Path("/app/backend/app/engine/dlna/device_server.py")
source = path.read_text(encoding="utf-8")

if "if buf.total_size <= 0:\n            return 0.0" not in source:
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
        # 未知长度的流式音频（如 MA 群组流）没有可信总时长。
        # 即使缓冲已下载完，Chunked/VBR MP3 也可能缺少可靠时长；PyAV 只用
        # 截断前缀按首帧码率估算，会把 131 秒误判成 52 秒并在中途“自然播完”。
        # 保持 0 表示未知，让音频按真实 EOF 自然结束。
        if buf.total_size <= 0:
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

if "def _stream_incomplete_buffer" not in source:
    old_handler = """    async def _handle_media_proxy(self, request: web.Request) -> web.StreamResponse:
"""
    new_handler = """    async def _stream_incomplete_buffer(
        self,
        request: web.Request,
        buf: MediaBuffer,
        content_type: str,
    ) -> web.StreamResponse:
        \"\"\"下载尚未完成时立即边缓冲边响应，避免音箱等首包超时暂停。\"\"\"
        token = request.match_info.get("token", "")
        entry = self._proxy_tokens.get(token)
        buffer_id, _entry_offset, udn = entry if entry else ("", 0, "")
        total_size = buf.total_size
        range_header = request.headers.get("Range")
        headers = {
            "Content-Type": content_type,
            "Accept-Ranges": "bytes" if total_size > 0 else "none",
        }
        status = 200
        range_start = 0
        range_end = total_size - 1 if total_size > 0 else None
        if range_header and total_size > 0:
            parsed = self._parse_range_header(range_header, total_size)
            if parsed is None:
                return web.Response(status=416, text="Range Not Satisfiable")
            range_start, range_end = parsed
            status = 206
            headers["Content-Range"] = (
                f"bytes {range_start}-{range_end}/{total_size}"
            )
            headers["Content-Length"] = str(range_end - range_start + 1)
        elif total_size > 0:
            headers["Content-Length"] = str(total_size)

        response = web.StreamResponse(status=status, headers=headers)
        if total_size <= 0:
            # 小爱 DLNA 播放器对 Transfer-Encoding: chunked 兼容性差。
            # MA 的 UGP 流本身就是无 Content-Length、靠连接关闭结束的，
            # 这里保持同样的 close-delimited 语义，避免代理改写 chunked。
            response.force_close()
            response._length_check = False
            response.headers["Connection"] = "close"
            response.headers["Cache-Control"] = "no-cache"
            response.headers["Pragma"] = "no-cache"
            response.headers["transferMode.dlna.org"] = "Streaming"
        log.info(
            f"流式代理开始: HTTP/{request.version.major}.{request.version.minor}, "
            f"range={request.headers.get('Range')}, total={total_size or '?'}"
        )
        expected = (
            range_end - range_start + 1 if range_end is not None else None
        )
        bytes_sent = 0
        pos = range_start
        try:
            await response.prepare(request)
            while True:
                contiguous = buf.contiguous_size
                if pos < contiguous:
                    chunk_end = min(contiguous, pos + 256 * 1024)
                    if range_end is not None:
                        chunk_end = min(chunk_end, range_end + 1)
                    chunk = await asyncio.to_thread(
                        buf.read_range, pos, chunk_end - pos
                    )
                    if not chunk:
                        raise ConnectionError(
                            f"缓冲文件读取提前结束 ({pos}/{contiguous})"
                        )
                    await response.write(chunk)
                    bytes_sent += len(chunk)
                    pos += len(chunk)
                    continue
                if buf.error:
                    raise ConnectionError(f"音频缓冲下载失败: {buf.error}")
                if buf.download_complete:
                    break
                if not await buf.wait_for_data(pos, timeout=30.0):
                    raise ConnectionError(f"等待音频数据超时 ({pos} bytes)")

            if expected is not None and bytes_sent < expected:
                raise ConnectionError(
                    f"流式响应提前结束 ({bytes_sent}/{expected} bytes)"
                )
            log.info(f"流式代理完成: {bytes_sent} bytes")
            await response.write_eof()
            if udn and buf.download_complete and not buf.error and bytes_sent > 0:
                renderer = self.renderers.get(udn)
                if renderer is not None and renderer._track_duration <= 0:
                    self._stream_delivered[udn] = buffer_id
                    log.info(
                        f"[{renderer.friendly_name}] 未知时长直播流已完整送达，等待收尾"
                    )
            return response
        except asyncio.CancelledError:
            raise
        except (ConnectionError, aiohttp.ClientError) as e:
            if expected is None or bytes_sent < expected:
                log.warning(
                    f"流式代理连接中断: {bytes_sent}/"
                    f"{expected if expected is not None else '?'} bytes ({e})"
                )
            return response
        except Exception as e:
            if expected is None or bytes_sent < expected:
                log.error(
                    f"流式代理响应失败 ({bytes_sent}/"
                    f"{expected if expected is not None else '?'} bytes): {e}"
                )
            return response

    async def _handle_media_proxy(self, request: web.Request) -> web.StreamResponse:
"""
    if old_handler not in source:
        raise SystemExit("media proxy handler patch anchor not found")
    source = source.replace(old_handler, new_handler, 1)

old_wait = """        # 等待下载完成
        await buf.wait_for_completion(timeout=120)
"""
new_wait = """        # 未知长度的流式源可能在数十秒内持续生成；等完整下载再响应会让
        # 小爱在约 10 秒无首包后自动暂停。头信息就绪后先开始增量转发。
        if not needs_conversion and base_offset == 0 and not buf.download_complete:
            await buf.wait_for_headers(timeout=15)
            if buf.error:
                log.error(f"音频缓冲未就绪: {buf.error}")
                return web.Response(status=502, text="Buffer Error")
            if not buf.download_complete:
                return await self._stream_incomplete_buffer(
                    request, buf, buf.content_type
                )

        # 等待下载完成
        await buf.wait_for_completion(timeout=120)
"""
if new_wait not in source:
    if old_wait not in source:
        raise SystemExit("media proxy wait patch anchor not found")
    source = source.replace(old_wait, new_wait, 1)

path.write_text(source, encoding="utf-8")

buffer_path = Path("/app/backend/app/engine/dlna/media_buffer.py")
buffer_source = buffer_path.read_text(encoding="utf-8")

if "async def wait_for_data" not in buffer_source:
    old_completion = """    async def wait_for_completion(self, timeout: float = 120.0):
"""
    new_completion = """    async def wait_for_data(
        self, offset: int, timeout: float = 30.0
    ) -> bool:
        \"\"\"等待从 offset 起出现新的连续数据，或下载结束/失败。\"\"\"
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while (
            self.contiguous_size <= offset
            and not self.download_complete
            and not self.error
        ):
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(0.05, remaining))
        return (
            self.contiguous_size > offset
            or self.download_complete
            or bool(self.error)
        )

    async def wait_for_completion(self, timeout: float = 120.0):
"""
    if old_completion not in buffer_source:
        raise SystemExit("media buffer wait patch anchor not found")
    buffer_source = buffer_source.replace(old_completion, new_completion, 1)

buffer_path.write_text(buffer_source, encoding="utf-8")

renderer_path = Path("/app/backend/app/engine/dlna/renderer.py")
renderer_source = renderer_path.read_text(encoding="utf-8")

if "# 保持代理屏蔽直到下一次 play() 主动解除" not in renderer_source:
    old_stop = """        # 停止后解除暂停屏蔽（暂停时会加入屏蔽集合）
        if self.resume_proxy_func:
            self.resume_proxy_func(self.udn)
"""
    new_stop = """        # 保持代理屏蔽直到下一次 play() 主动解除。
        # 部分小爱型号收到 MiNA stop 后仍会重新拉取同一 URL 从头播放；
        # 立即解除屏蔽会让它马上重连并循环，导致停止失效。
"""
    if old_stop not in renderer_source:
        raise SystemExit("renderer stop proxy-resume patch anchor not found")
    renderer_source = renderer_source.replace(old_stop, new_stop, 1)

if "# 自然播完后同样屏蔽代理，防止音箱重连循环" not in renderer_source:
    old_natural_end = """            # 没有预设下一首 — 模拟"自然播完"信号
            # 将位置设到曲末，让控制端判定为自然结束并自动推进播放列表
            # 先停止当前播放，确保不会卡在最后三秒
            if self.speaker:
                await self.speaker.stop()
"""
    new_natural_end = """            # 没有预设下一首 — 模拟"自然播完"信号
            # 将位置设到曲末，让控制端判定为自然结束并自动推进播放列表
            # 自然播完后同样屏蔽代理，并进入用户停止态防止云端回写状态
            self._user_stopped = True
            if self.abort_proxy_func:
                self.abort_proxy_func(self.udn)
            if self.speaker:
                await self.speaker.stop()
"""
    if old_natural_end not in renderer_source:
        raise SystemExit("renderer natural-end proxy-block patch anchor not found")
    renderer_source = renderer_source.replace(old_natural_end, new_natural_end, 1)

renderer_path.write_text(renderer_source, encoding="utf-8")

# ---------------- p6: 停止态锁死 + 直播流播完收尾 ----------------

source = path.read_text(encoding="utf-8")

if "self._stream_delivered: dict[str, str] = {}" not in source:
    old = "        self._paused_proxy_udns: set[str] = set()\n"
    new = (
        "        self._paused_proxy_udns: set[str] = set()\n"
        "        # 未知时长直播流完整交付标记: udn -> buffer_id\n"
        "        self._stream_delivered: dict[str, str] = {}\n"
    )
    if old not in source:
        raise SystemExit("p6 stream_delivered init anchor not found")
    source = source.replace(old, new, 1)

old_abort = """    def abort_proxy_for_renderer(self, udn: str):
        \"\"\"立即中止指定渲染器的所有活跃代理连接，并屏蔽后续重连请求\"\"\"
        self._paused_proxy_udns.add(udn)
"""
new_abort = """    def abort_proxy_for_renderer(self, udn: str):
        \"\"\"立即中止指定渲染器的所有活跃代理连接，并屏蔽后续重连请求\"\"\"
        self._paused_proxy_udns.add(udn)
        self._stream_delivered.pop(udn, None)
"""
if new_abort not in source:
    if old_abort not in source:
        raise SystemExit("p6 abort_proxy anchor not found")
    source = source.replace(old_abort, new_abort, 1)

old_resume = """    def resume_proxy_for_renderer(self, udn: str):
        \"\"\"恢复渲染器的代理访问（播放/停止时调用）\"\"\"
        self._paused_proxy_udns.discard(udn)
"""
new_resume = """    def resume_proxy_for_renderer(self, udn: str):
        \"\"\"恢复渲染器的代理访问（播放/停止时调用）\"\"\"
        self._paused_proxy_udns.discard(udn)
        self._stream_delivered.pop(udn, None)
"""
if new_resume not in source:
    if old_resume not in source:
        raise SystemExit("p6 resume_proxy anchor not found")
    source = source.replace(old_resume, new_resume, 1)

old_proxy_head = """        # 暂停中的渲染器，拒绝代理请求（防止音箱重连拉取音频）
        if udn and udn in self._paused_proxy_udns:
            log.info(f"[{udn}] 暂停中，拒绝代理请求")
            return web.Response(status=403, text="Paused")

        buf = self._media_buffers.get(buffer_id)
"""
new_proxy_head = """        # 暂停中的渲染器，拒绝代理请求（防止音箱重连拉取音频）
        if udn and udn in self._paused_proxy_udns:
            log.info(f"[{udn}] 暂停中，拒绝代理请求")
            return web.Response(status=403, text="Paused")

        # 未知时长直播流已完整送达后，同一音箱再次从头拉同一缓冲，
        # 说明音箱播到 EOF 后准备自动重播；按自然播完收尾并拒绝。
        if udn and self._stream_delivered.get(udn) == buffer_id:
            renderer = self.renderers.get(udn)
            range_header = request.headers.get("Range") or ""
            if (
                renderer is not None
                and renderer._track_duration <= 0
                and base_offset == 0
                and (not range_header or range_header.startswith("bytes=0-"))
            ):
                self._stream_delivered.pop(udn, None)
                log.info(f"[{renderer.friendly_name}] 直播流已送至结尾，阻止尾流重播")
                asyncio.get_running_loop().create_task(
                    renderer.next_track(automatic=True)
                )
                return web.Response(status=403, text="Stream Ended")

        buf = self._media_buffers.get(buffer_id)
"""
if "直播流已送至结尾，阻止尾流重播" not in source:
    if old_proxy_head not in source:
        raise SystemExit("p6 media proxy head anchor not found")
    source = source.replace(old_proxy_head, new_proxy_head, 1)

old_sync = """        new_state = {
            0: TRANSPORT_STATE_STOPPED,
            1: TRANSPORT_STATE_PLAYING,
            2: TRANSPORT_STATE_PAUSED,
        }.get(speaker_status, TRANSPORT_STATE_STOPPED)

        if renderer.transport_state == new_state:
            return
"""
new_sync = """        new_state = {
            0: TRANSPORT_STATE_STOPPED,
            1: TRANSPORT_STATE_PLAYING,
            2: TRANSPORT_STATE_PAUSED,
        }.get(speaker_status, TRANSPORT_STATE_STOPPED)

        if renderer.transport_state == new_state:
            return

        # 控制端已明确 Stop：保持 STOPPED，不让云端巡检把旧 PLAYING/PAUSED
        # 同步回来（MiAir 的停止常以 pause 下发，云端会持续上报暂停）。
        # 下一次 play() 会清除 _user_stopped，恢复常规同步。
        if (
            renderer._user_stopped
            and renderer.transport_state == TRANSPORT_STATE_STOPPED
            and new_state in (TRANSPORT_STATE_PLAYING, TRANSPORT_STATE_PAUSED)
        ):
            return

        # 未知时长直播流已完整送达：音箱上报暂停/停止说明它已播到结尾，
        # 转为自然播完并进入停止态，而不是按普通暂停保持。
        current_buffer = self._url_to_buffer.get(renderer.current_uri)
        if (
            current_buffer
            and self._stream_delivered.get(udn) == current_buffer
            and new_state != TRANSPORT_STATE_PLAYING
            and renderer.transport_state == TRANSPORT_STATE_PLAYING
            and not renderer._user_stopped
        ):
            self._stream_delivered.pop(udn, None)
            log.info(
                f"[{renderer.friendly_name}] 直播流播放到结尾，"
                f"按自然播完处理（云端状态 {new_state}）"
            )
            await renderer.next_track(automatic=True)
            return
"""
if "直播流播放到结尾" not in source:
    if old_sync not in source:
        raise SystemExit("p6 sync_renderer_state anchor not found")
    source = source.replace(old_sync, new_sync, 1)

path.write_text(source, encoding="utf-8")
