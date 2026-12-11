const mongoose = require('mongoose');
const { env } = require('../config/env');
const logger = require('../utils/logger');
const { ActivityLog, ErrorLog } = require('./models');

let connected = false;

async function connectDatabase(uri = env.mongodbUri) {
  if (connected && mongoose.connection.readyState === 1) {
    return mongoose.connection;
  }

  mongoose.set('strictQuery', true);
  await mongoose.connect(uri, {
    serverSelectionTimeoutMS: 5000,
    maxPoolSize: 10
  });
  connected = true;

  logger.attachDbSink(async (entry) => {
    if (mongoose.connection.readyState !== 1) return;
    try {
      if (entry.level === 'error') {
        await ErrorLog.create({
          requestId: entry.requestId || '',
          category: entry.category || 'SYSTEM',
          message: entry.message,
          code: entry.code || '',
          meta: entry
        });
      } else {
        await ActivityLog.create({
          requestId: entry.requestId || '',
          category: entry.category || 'SYSTEM',
          level: entry.level,
          message: entry.message,
          meta: entry
        });
      }
    } catch {
      // Avoid recursive logging loops on transient DB write errors
    }
  });

  logger.info('DB', 'Connected to MongoDB successfully');
  return mongoose.connection;
}

function isDatabaseConnected() {
  return mongoose.connection.readyState === 1;
}

async function disconnectDatabase() {
  if (mongoose.connection.readyState !== 0) {
    await mongoose.disconnect();
    connected = false;
  }
}

module.exports = {
  connectDatabase,
  isDatabaseConnected,
  disconnectDatabase
};
