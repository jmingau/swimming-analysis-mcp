/*
 Navicat Premium Dump SQL

 Source Server         : app01-insectau-aliyun
 Source Server Type    : PostgreSQL
 Source Server Version : 170006 (170006)
 Source Host           : 8.138.172.127:15432
 Source Catalog        : swimming_db
 Source Schema         : raw_data

 Target Server Type    : PostgreSQL
 Target Server Version : 170006 (170006)
 File Encoding         : 65001

 Date: 04/02/2026 14:01:51
*/


-- ----------------------------
-- Table structure for personal_swimming_data
-- ----------------------------
DROP TABLE IF EXISTS "raw_data"."personal_swimming_data";
CREATE TABLE "raw_data"."personal_swimming_data" (
  "record_date" timestamp(6) NOT NULL,
  "swimming_style" varchar(20) COLLATE "pg_catalog"."default" NOT NULL,
  "duration" varchar(12) COLLATE "pg_catalog"."default" NOT NULL,
  "distance" int2,
  "average_pace" varchar(12) COLLATE "pg_catalog"."default",
  "stroke_rate" int2,
  "stroke_distance" int2,
  "stroke_count" int2,
  "calorie_burnt" int2,
  "average_heart_rate" int2,
  "max_heart_rate" int2,
  "min_heart_rate" int2,
  "pool_length" char(3) COLLATE "pg_catalog"."default",
  "swolf" int2,
  "heart_rate_zone_distribution" varchar(100) COLLATE "pg_catalog"."default",
  "moving_time" varchar(12) COLLATE "pg_catalog"."default",
  "rest_time" varchar(12) COLLATE "pg_catalog"."default",
  "tss" int2,
  "epoc" int2,
  "pte" float4,
  "temperature" int2,
  "personal_feeling" varchar(200) COLLATE "pg_catalog"."default",
  "remark" varchar(1000) COLLATE "pg_catalog"."default",
  "created_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "raw_data"."personal_swimming_data" OWNER TO "swimming_coach";
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."record_date" IS '游泳日期（格式：YYYY-MM-DD HH:mm:ss）';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."swimming_style" IS '泳姿, 可供选择：自由泳，蛙泳，仰泳，蝶泳，混合泳';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."duration" IS '运动时长, 格式：分''秒，如02''20表示2分20秒';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."distance" IS '游泳距离(m)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."average_pace" IS '平均配速(/100m)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."stroke_rate" IS '划水速率(/min)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."stroke_distance" IS '划水距离(cm)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."stroke_count" IS '划水次数';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."calorie_burnt" IS '热量消耗(kcal)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."average_heart_rate" IS '平均心率(bpm)';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."max_heart_rate" IS '最大心率（单位：bpm）';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."min_heart_rate" IS '最小心率（单位：bpm）';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."pool_length" IS '泳池长度, 可供选择：25m和50m';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."swolf" IS 'SWOLF';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."heart_rate_zone_distribution" IS '各区间心率情况';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."moving_time" IS '游泳过程中运动时间，格式：分''秒';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."rest_time" IS '中间休息时间，格式：分''秒';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."temperature" IS '池水温度，如30表示30度';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."personal_feeling" IS '个人感受';
COMMENT ON COLUMN "raw_data"."personal_swimming_data"."remark" IS '备注';

-- ----------------------------
-- Primary Key structure for table personal_swimming_data
-- ----------------------------
ALTER TABLE "raw_data"."personal_swimming_data" ADD CONSTRAINT "personal_swimming_data_pkey" PRIMARY KEY ("record_date");
