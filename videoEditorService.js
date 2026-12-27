const path = require('path');
const fs = require('fs');
const { randomUUID } = require('node:crypto');
const { uploadDir, ensureDirectory, findFfmpeg } = require('./runtimePaths');
const { execFile } = require('child_process');
const ffmpeg = require('fluent-ffmpeg');
const ffmpegPath = findFfmpeg();

ffmpeg.setFfmpegPath(ffmpegPath);

function getYtDlpPath() {
  const wingetLink = path.join(process.env.LOCALAPPDATA || '', 'Microsoft', 'WinGet', 'Links', 'yt-dlp.exe');
  if (fs.existsSync(wingetLink)) return wingetLink;
  return 'yt-dlp';
}

function downloadVideoWithYtDlp(videoUrl, outputDir, { startTime = 0, duration = 0 } = {}) {
  return new Promise((resolve, reject) => {
    const ytDlp = getYtDlpPath();
    const outTemplate = path.join(ensureDirectory(outputDir), `yt_${randomUUID()}.%(ext)s`);
    const args = [
      '--js-runtimes', `node:${process.execPath}`,
      ...(ffmpegPath === 'ffmpeg' ? [] : ['--ffmpeg-location', ffmpegPath]),
      '--no-playlist',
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

const EDITED_DIR = path.join(uploadDir, 'edited');

/**
 * Automatically edits a video for YouTube Shorts / Instagram Reels / Facebook:
 * - Optional 9:16 vertical conversion (1080x1920 with blurred background)
 * - Optional start/duration trim
 * - Optional speed adjustment (e.g. 1.0 - 1.5x)
 * - Optional burned-in hook/watermark text
 */
function processVideo({
  inputPath,
  customAudioPath = '',
  muteAudio = false,
  convertToVertical = true,
  startTime = 0,
  duration = 0,
  speed = 1.0,
  overlayText = '',
  onProgress = null
}) {
  return new Promise((resolve, reject) => {
    if (!inputPath || !fs.existsSync(inputPath)) {
      return reject(new Error('Input video file not found.'));
    }

    const outName = `edited_${randomUUID()}.mp4`;
    const outputPath = path.join(ensureDirectory(EDITED_DIR), outName);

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

    const spd = Number(speed) || 1.0;

    if (convertToVertical) {
      let filterChain = 'split[original][copy];[copy]scale=360:640:force_original_aspect_ratio=increase,crop=360:640,boxblur=8:4,scale=1080:1920[bg];[original]scale=1080:1920:force_original_aspect_ratio=decrease[fg];[bg][fg]overlay=(W-w)/2:(H-h)/2,eq=contrast=1.05:saturation=1.08';
      if (spd !== 1.0 && spd >= 0.5 && spd <= 2.0) {
        filterChain += `,setpts=${(1 / spd).toFixed(2)}*PTS`;
      }
      if (overlayText && overlayText.trim()) {
        const safeText = overlayText.trim().replace(/:/g, '\\:').replace(/'/g, "\\'");
        filterChain += `,drawtext=text='${safeText}':fontcolor=white:fontsize=46:box=1:boxcolor=black@0.65:boxborderw=14:x=(w-text_w)/2:y=120`;
      }
      command = command.complexFilter(filterChain);
    } else {
      const videoFilters = ['eq=contrast=1.05:saturation=1.08'];
      if (spd !== 1.0 && spd >= 0.5 && spd <= 2.0) {
        videoFilters.push(`setpts=${(1 / spd).toFixed(2)}*PTS`);
      }
      if (overlayText && overlayText.trim()) {
        const safeText = overlayText.trim().replace(/:/g, '\\:').replace(/'/g, "\\'");
        videoFilters.push(
          `drawtext=text='${safeText}':fontcolor=white:fontsize=46:box=1:boxcolor=black@0.65:boxborderw=14:x=(w-text_w)/2:y=120`
        );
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
      outputOpts.push('-map 0:v:0', '-map 1:a:0', '-c:a aac', '-b:a 128k', '-shortest');
    } else if (muteAudio) {
      outputOpts.push('-an');
    } else {
      if (spd !== 1.0 && spd >= 0.5 && spd <= 2.0) {
        command = command.audioFilters(`atempo=${spd}`);
      }
      outputOpts.push('-c:a aac', '-b:a 128k');
    }

    command
      .outputOptions(outputOpts)
      .on('progress', (p) => {
        if (typeof onProgress === 'function' && p && typeof p.percent === 'number') {
          onProgress(Math.min(99, Math.max(1, Math.round(p.percent))));
        }
      })
      .on('end', () => {
        resolve({
          fileName: outName,
          filePath: outputPath,
          publicUrl: `/uploads/edited/${outName}`
        });
      })
      .on('error', (err) => {
        reject(new Error(`FFmpeg processing error: ${err.message}`));
      })
      .save(outputPath);
  });
}

module.exports = {
  processVideo,
  downloadVideoWithYtDlp
};
