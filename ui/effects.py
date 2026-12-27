"""Speed / pitch / volume / depth applied to generated audio (TTS tab and voice changer)."""
import traceback


class EffectsMixin:
    def _fx_track(self, var, key):
        """Mirror a Tk variable into a plain dict so worker threads can read
        it safely (calling .get() on a Tk variable off the main thread isn't)."""
        vals = self.__dict__.setdefault(
            "_fx_vals",
            {"speed": 1.0, "pitch": 0.0, "volume": 1.0, "depth": 0.0, "bass": 0.0, "echo": 0.0, "echo_ms": 250.0, "expr": 0.0, "expr_tone": 1.0,
             "expr_loud": 1.0, "expr_pace": 1.0, "expr_auto": 1.0,
             "vc_speed": 1.0, "vc_pitch": 0.0, "vc_depth": 0.0, "vc_bass": 0.0,
             "vc_echo": 0.0, "vc_echo_ms": 250.0})
        def _upd(*_):
            try:
                vals[key] = float(var.get())
            except Exception:
                pass
        var.trace_add("write", _upd)
        _upd()


    def _apply_tts_fx(self, path, speed_key, pitch_key, volume_key=None, depth_key=None,
                      quiet=False, bass_key=None):
        """Apply speed/pitch/volume to the WAV at `path`. Sliders and curves are
        either/or: in Curves mode the slider values are ignored. Returns a short
        human-readable summary for the status line."""
        vals = getattr(self, "_fx_vals", {})
        sp = vals.get(speed_key, 1.0)
        pt = vals.get(pitch_key, 0.0)
        vol = vals.get(volume_key, 1.0) if volume_key else 1.0
        dp = vals.get(depth_key, 0.0) if depth_key else 0.0     # UI: + = deeper
        bs = vals.get(bass_key, 0.0) if bass_key else 0.0
        try:
            import audio_fx
            cv = None
            c = getattr(self, "_curves", None) if speed_key == "speed" else None
            if c and c.get("on"):
                cv = {"smooth": c["smooth"], "speed": list(c["speed"]),
                      "pitch": list(c["pitch"]), "volume": list(c["volume"])}
                sp, pt, vol = 1.0, 0.0, 1.0      # curves replace the sliders
            # formant_shift semitones are the opposite sign: deeper = formants DOWN
            changed = audio_fx.apply_fx(path, sp, pt, curves=cv, volume=vol, depth=-dp, bass=bs)
            dtxt = f", depth {dp:+.1f}" if abs(dp) >= 0.05 else ""
            dtxt += f", bass {bs:+.0f} dB" if abs(bs) >= 0.05 else ""
            if cv:
                text = ("curves applied" if changed
                        else "curves ON but all flat - audio unchanged") + dtxt
            elif changed:
                text = (f"sliders: speed {sp:.2f}x, pitch {pt:+.1f} st, "
                        f"volume {vol*100:.0f}%" + dtxt)
            else:
                text = "no effects (sliders at default)"
            if not quiet:                   # long texts apply effects once per part
                print(f"[AVS] FX: {text}")
            return text
        except Exception:
            print("[AVS] FX skipped (audio unchanged):")
            traceback.print_exc()
            return "effects FAILED - audio unchanged (see terminal)"
