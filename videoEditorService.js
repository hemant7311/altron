const path = require('path');
const fs = require('fs');
const crypto = require('crypto');
const { execFile } = require('child_process');
const ffmpeg = require('fluent-ffmpeg');
const ffmpegPath = require('ffmpeg-static');
const { env } = require('./src/config/env');

ffmpeg.setFfmpegPath(ffmpegPath);

const EDITED_DIR = path.join(env.uploadDir, 'edited');
const TMP_DIR = path.join(env.uploadDir, '.tmp');
[EDITED_DIR, TMP_DIR].forEach((dir) => {
  if (!fs.existsSync(dir)) fs.mkdirSync(dir, { recursive: true });
});

// Track running ffmpeg commands by jobId so they can be cancelled safely
const activeFfmpegProcesses = new Map();

function getYtDlpPath() {
  const wingetLink = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links', 'yt-dlp.exe');
  if (fs.existsSync(wingetLink)) return wingetLink;
  return 'yt-dlp';
}

function escapeFilterPath(filePath) {
  // Escape backslashes and colons for FFmpeg filter options on Windows/Linux
  return String(filePath)
    .replace(/\\/g, '/')
    .replace(/:/g, '\\:')
    .replace(/'/g, "\\'");
}

function downloadVideoWithYtDlp(videoUrl, outputDir, { startTime = 0, duration = 0 } = {}) {
  return new Promise((resolve, reject) => {
    const ytDlp = getYtDlpPath();
    const outTemplate = path.join(outputDir, `yt_${Date.now()}.%(ext)s`);
    const args = [
      '--js-runtimes', `node:${process.execPath}`,
      '--ffmpeg-location', ffmpegPath,
      '--no-playlist',
      '--max-filesize', '450M',
      '-f', 'bestvideo[ext=mp4][height<=720]+bestaudio[ext=m4a]/best[ext=mp4]/best',
      '--merge-output-format', 'mp4',
      '-o', outTemplate,
      '--print', 'after_move:filepath'
    ];
    if (Number(duration) > 0) {
      const s = Math.max(0, Number(startTime) || 0);
      const e = s + Number(duration);
      args.push('--download-sections', `*${s}-${e}`);
    }
    args.push(videoUrl);

    execFile(ytDlp, args, { maxBuffer: 10 * 1024 * 1024, timeout: 120000 }, (err, stdout, stderr) => {
      if (err) {
        return reject(new Error(`yt-dlp download failed: ${err.killed ? 'Download timed out after 2 minutes.' : (stderr || err.message)}`));
      }
      const lines = stdout.trim().split(/\r?\n/).map(l => l.trim()).filter(Boolean);
      const downloadedPath = lines[lines.length - 1];
      if (!downloadedPath || !fs.existsSync(downloadedPath)) {
        return reject(new Error('yt-dlp did not produce an output video file.'));
      }
      resolve(downloadedPath);
    });
  });
}

function parseFfmpegMetadata(stderrText) {
  const text = String(stderrText || '');
  const videoMatch = text.match(/Stream\s+#\d+:\d+[^:]*:\s+Video:\s+([^,\s(]+)[^]*?(\d{2,5})x(\d{2,5})/i);
  if (!videoMatch) {
    return null;
  }
  const durMatch = text.match(/Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)/i);
  const duration = durMatch
    ? (Number(durMatch[1]) * 3600) + (Number(durMatch[2]) * 60) + Number(durMatch[3])
    : 0;
  const hasAudio = /Stream\s+#\d+:\d+[^:]*:\s+Audio:/i.test(text);
  return {
    duration,
    width: Number(videoMatch[2]) || 0,
    height: Number(videoMatch[3]) || 0,
    codec: videoMatch[1] || 'unknown',
    hasAudio
  };
}

function probeMedia(filePath) {
  return new Promise((resolve, reject) => {
    if (!filePath || !fs.existsSync(filePath)) {
      return reject(new Error('Invalid media file: File does not exist.'));
    }
    execFile(ffmpegPath, ['-hide_banner', '-i', filePath], { maxBuffer: 2 * 1024 * 1024, timeout: 15000 }, (_err, _stdout, stderr) => {
      const parsed = parseFfmpegMetadata(stderr);
      if (!parsed) {
        return reject(new Error('No valid video stream found in file.'));
      }
      resolve(parsed);
    });
  });
}

function buildDrawtextFilter(textFilePath) {
  const escaped = escapeFilterPath(textFilePath);
  return `drawtext=textfile='${escaped}':fontcolor=white:fontsize=46:box=1:boxcolor=black@0.65:boxborderw=14:x=(w-text_w)/2:y=120`;
}

function cancelVideoProcess(jobId) {
  const cmd = activeFfmpegProcesses.get(jobId);
  if (!cmd) return false;
  try {
    cmd.kill('SIGKILL');
    activeFfmpegProcesses.delete(jobId);
    return true;
  } catch {
    return false;
  }
}

function cleanupTempFiles(maxAgeHours = env.mediaRetentionHours || 72) {
  const removed = [];
  const cutoff = Date.now() - maxAgeHours * 60 * 60 * 1000;

  // Always remove orphaned partial downloads (.part, .ytdl) older than 1 hour
  try {
    for (const name of fs.readdirSync(env.uploadDir)) {
      const full = path.join(env.uploadDir, name);
      const stat = fs.statSync(full);
      if (!stat.isFile()) continue;
      if ((name.endsWith('.part') || name.endsWith('.ytdl')) && (Date.now() - stat.mtimeMs > 60 * 60 * 1000)) {
        fs.unlinkSync(full);
        removed.push(name);
      } else if ((name.startsWith('url_') || name.startsWith('yt_')) && stat.mtimeMs < cutoff) {
        fs.unlinkSync(full);
        removed.push(name);
      }
    }
  } catch {}

  try {
    for (const name of fs.readdirSync(TMP_DIR)) {
      const full = path.join(TMP_DIR, name);
      const stat = fs.statSync(full);
      if (stat.isFile() && stat.mtimeMs < Date.now() - 3600 * 1000) {
        fs.unlinkSync(full);
        removed.push(`.tmp/${name}`);
      }
    }
  } catch {}

  return removed;
}

/**
 * Automatically edits a video for YouTube Shorts / Instagram Reels / Facebook:
 * - Optional 9:16 vertical conversion (1080x1920 with blurred background)
 * - Optional start/duration trim & center crop
 * - Optional speed adjustment (0.5 - 2.0x)
 * - Safe textfile-based drawtext overlay & optional SRT subtitle burn-in
 */
function processVideo({
  jobId = '',
  inputPath,
  customAudioPath = '',
  muteAudio = false,
  hasSourceAudio = true,
  convertToVertical = true,
  cropSquare = false,
  startTime = 0,
  duration = 0,
  speed = 1.0,
  overlayText = '',
  subtitleText = '',
  onProgress = null
}) {
  return new Promise((resolve, reject) => {
    if (!inputPath || !fs.existsSync(inputPath)) {
      return reject(new Error('Input video file not found.'));
    }

    const outName = `edited_${Date.now()}_${crypto.randomBytes(3).toString('hex')}.mp4`;
    const outputPath = path.join(EDITED_DIR, outName);

    const tempFiles = [];
    const cleanup = () => {
      if (jobId) activeFfmpegProcesses.delete(jobId);
      for (const f of tempFiles) {
        try { if (fs.existsSync(f)) fs.unlinkSync(f); } catch {}
      }
    };

    let textFilePath = '';
    if (overlayText && overlayText.trim()) {
      textFilePath = path.join(TMP_DIR, `txt_${Date.now()}_${crypto.randomBytes(3).toString('hex')}.txt`);
      // Limit to 120 chars and strip control characters to prevent unexpected layout issues
      const cleanOverlay = overlayText.trim().replace(/[\r\n\0]/g, ' ').slice(0, 120);
      fs.writeFileSync(textFilePath, cleanOverlay, 'utf-8');
      tempFiles.push(textFilePath);
    }

    let srtFilePath = '';
    if (subtitleText && subtitleText.trim()) {
      srtFilePath = path.join(TMP_DIR, `sub_${Date.now()}_${crypto.randomBytes(3).toString('hex')}.srt`);
      const cleanSub = subtitleText.trim().replace(/[\0]/g, '');
      const srtBody = cleanSub.includes('-->')
        ? cleanSub
        : `1\n00:00:00,200 --> 00:00:59,000\n${cleanSub.slice(0, 220)}\n`;
      fs.writeFileSync(srtFilePath, srtBody, 'utf-8');
      tempFiles.push(srtFilePath);
    }

    let command = ffmpeg(inputPath);
    const hasCustomAudio = customAudioPath && fs.existsSync(customAudioPath);
    if (hasCustomAudio) {
      command = command.input(customAudioPath);
    }

    if (Number(startTime) > 0) {
      command = command.setStartTime(Number(startTime));
    }
    if (Number(duration) > 0) {
      command = command.setDuration(Number(duration));
    }

    const spd = Math.min(2.0, Math.max(0.5, Number(speed) || 1.0));

    if (convertToVertical) {
      let filterChain = 'split[original][copy];[copy]scale=360:640:force_original_aspect_ratio=increase,crop=360:640,boxblur=8:4,scale=1080:1920[bg];[original]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,eq=contrast=1.05:saturation=1.08';
      if (spd !== 1.0) {
        filterChain += `,setpts=${(1 / spd).toFixed(2)}*PTS`;
      }
      if (textFilePath) {
        filterChain += `,${buildDrawtextFilter(textFilePath)}`;
      }
      if (srtFilePath) {
        filterChain += `,subtitles='${escapeFilterPath(srtFilePath)}'`;
      }
      filterChain += '[vout]';
      command = command.complexFilter(filterChain, ['vout']);
    } else {
      const videoFilters = [];
      if (cropSquare) {
        videoFilters.push("crop='min(iw,ih)':'min(iw,ih)'");
      }
      videoFilters.push('eq=contrast=1.05:saturation=1.08');
      if (spd !== 1.0) {
        videoFilters.push(`setpts=${(1 / spd).toFixed(2)}*PTS`);
      }
      if (textFilePath) {
        videoFilters.push(buildDrawtextFilter(textFilePath));
      }
      if (srtFilePath) {
        videoFilters.push(`subtitles='${escapeFilterPath(srtFilePath)}'`);
      }
      command = command.videoFilters(videoFilters);
    }

    const outputOpts = [
      '-c:v libx264',
      '-preset ultrafast',
      '-threads 0',
      '-crf 24',
      '-movflags +faststart'
    ];

    if (hasCustomAudio) {
      if (!convertToVertical) outputOpts.push('-map 0:v:0');
      outputOpts.push('-map 1:a:0', '-c:a aac', '-b:a 128k', '-shortest');
    } else if (muteAudio || !hasSourceAudio) {
      outputOpts.push('-an');
    } else {
      if (convertToVertical) outputOpts.push('-map 0:a:0?');
      if (spd !== 1.0) {
        command = command.audioFilters(`atempo=${spd}`);
      }
      outputOpts.push('-c:a aac', '-b:a 128k');
    }

    if (jobId) activeFfmpegProcesses.set(jobId, command);

    command
      .outputOptions(outputOpts)
      .on('progress', (p) => {
        if (typeof onProgress === 'function' && p && typeof p.percent === 'number') {
          onProgress(Math.min(99, Math.max(1, Math.round(p.percent))));
        }
      })
      .on('end', () => {
        cleanup();
        resolve({
          fileName: outName,
          filePath: outputPath,
          publicUrl: `/uploads/edited/${outName}`
        });
      })
      .on('error', (err) => {
        cleanup();
        try { if (fs.existsSync(outputPath)) fs.unlinkSync(outputPath); } catch {}
        reject(new Error(`FFmpeg processing error: ${err.message}`));
      })
      .save(outputPath);
  });
}

module.exports = {
  processVideo,
  downloadVideoWithYtDlp,
  probeMedia,
  parseFfmpegMetadata,
  cancelVideoProcess,
  cleanupTempFiles,
  buildDrawtextFilter,
  escapeFilterPath
};
