/*
 Navicat Premium Dump SQL

 Source Server         : app01-insectau-aliyun
 Source Server Type    : PostgreSQL
 Source Server Version : 170006 (170006)
 Source Host           : 8.138.172.127:15432
 Source Catalog        : swimming_db
 Source Schema         : analysis_data

 Target Server Type    : PostgreSQL
 Target Server Version : 170006 (170006)
 File Encoding         : 65001

 Date: 04/02/2026 14:02:03
*/


-- ----------------------------
-- Type structure for enum_feeling_type
-- ----------------------------
DROP TYPE IF EXISTS "analysis_data"."enum_feeling_type";
CREATE TYPE "analysis_data"."enum_feeling_type" AS ENUM (
  '轻松',
  '正常',
  '费力'
);
ALTER TYPE "analysis_data"."enum_feeling_type" OWNER TO "postgres";

-- ----------------------------
-- Type structure for enum_pool_length
-- ----------------------------
DROP TYPE IF EXISTS "analysis_data"."enum_pool_length";
CREATE TYPE "analysis_data"."enum_pool_length" AS ENUM (
  '25m',
  '50m'
);
ALTER TYPE "analysis_data"."enum_pool_length" OWNER TO "postgres";

-- ----------------------------
-- Type structure for enum_progress_trend_type
-- ----------------------------
DROP TYPE IF EXISTS "analysis_data"."enum_progress_trend_type";
CREATE TYPE "analysis_data"."enum_progress_trend_type" AS ENUM (
  '明显进步',
  '小幅进步',
  '保持',
  '退步'
);
ALTER TYPE "analysis_data"."enum_progress_trend_type" OWNER TO "postgres";

-- ----------------------------
-- Sequence structure for monthly_summary_month_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "analysis_data"."monthly_summary_month_id_seq";
CREATE SEQUENCE "analysis_data"."monthly_summary_month_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "analysis_data"."monthly_summary_month_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for personal_baseline_metrics_metric_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "analysis_data"."personal_baseline_metrics_metric_id_seq";
CREATE SEQUENCE "analysis_data"."personal_baseline_metrics_metric_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "analysis_data"."personal_baseline_metrics_metric_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Sequence structure for weekly_summary_week_id_seq
-- ----------------------------
DROP SEQUENCE IF EXISTS "analysis_data"."weekly_summary_week_id_seq";
CREATE SEQUENCE "analysis_data"."weekly_summary_week_id_seq" 
INCREMENT 1
MINVALUE  1
MAXVALUE 2147483647
START 1
CACHE 1;
ALTER SEQUENCE "analysis_data"."weekly_summary_week_id_seq" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for monthly_summary
-- ----------------------------
DROP TABLE IF EXISTS "analysis_data"."monthly_summary";
CREATE TABLE "analysis_data"."monthly_summary" (
  "month_id" int4 NOT NULL DEFAULT nextval('"analysis_data".monthly_summary_month_id_seq'::regclass),
  "month_date" date NOT NULL,
  "total_sessions" int4 NOT NULL DEFAULT 0,
  "total_distance" int4 NOT NULL DEFAULT 0,
  "total_duration" float4 NOT NULL,
  "stroke_distance_distribution" jsonb,
  "stroke_sessions_distribution" jsonb,
  "main_stroke_avg_pace" jsonb,
  "pace_trend_analysis" varchar(250) COLLATE "pg_catalog"."default",
  "avg_training_frequency" numeric(5,2),
  "max_interval_days" int4,
  "training_day_distribution" jsonb,
  "main_stroke_technical_indicators" jsonb,
  "progress_highlights" varchar(250) COLLATE "pg_catalog"."default",
  "existing_issues" varchar(250) COLLATE "pg_catalog"."default",
  "updated_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "analysis_data"."monthly_summary" OWNER TO "swimming_coach";
COMMENT ON COLUMN "analysis_data"."monthly_summary"."month_id" IS '月度ID，主键';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."month_date" IS '月份日期（存储每月1号）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."total_sessions" IS '总训练次数';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."total_distance" IS '总距离（米）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."total_duration" IS '总训练时长(秒)';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."stroke_distance_distribution" IS '泳姿距离分布（JSON格式）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."stroke_sessions_distribution" IS '泳姿次数分布（JSON格式）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."main_stroke_avg_pace" IS '主要泳姿平均配速（JSON格式）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."pace_trend_analysis" IS '配速趋势分析（文字描述）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."avg_training_frequency" IS '平均训练频率（次/周）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."max_interval_days" IS '最长间隔天数（两次训练之间）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."training_day_distribution" IS '训练日分布（JSON格式，周一至周日）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."main_stroke_technical_indicators" IS '主要泳姿技术指标（JSON格式，如SWOLF、划频等）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."progress_highlights" IS '进步亮点（文字描述）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."existing_issues" IS '存在问题（文字描述）';
COMMENT ON COLUMN "analysis_data"."monthly_summary"."updated_at" IS '更新时间';
COMMENT ON TABLE "analysis_data"."monthly_summary" IS '月度游泳训练汇总统计表';

-- ----------------------------
-- Table structure for personal_baseline_metrics
-- ----------------------------
DROP TABLE IF EXISTS "analysis_data"."personal_baseline_metrics";
CREATE TABLE "analysis_data"."personal_baseline_metrics" (
  "metric_id" int4 NOT NULL DEFAULT nextval('"analysis_data".personal_baseline_metrics_metric_id_seq'::regclass),
  "stroke" varchar(20) COLLATE "pg_catalog"."default" NOT NULL,
  "distance" int4 NOT NULL,
  "pool_length" "analysis_data"."enum_pool_length" NOT NULL,
  "best_time_seconds" float4,
  "best_time_date" date,
  "best_swolf_value" int4,
  "best_heart_rate_efficiency" float4,
  "recent_performance_time" float4,
  "recent_performance_date" date,
  "recent_performance_feeling" "analysis_data"."enum_feeling_type",
  "progress_trend" "analysis_data"."enum_progress_trend_type",
  "next_target_seconds" float4,
  "next_target_type" varchar(20) COLLATE "pg_catalog"."default",
  "target_set_date" date,
  "total_training_sessions" int4 DEFAULT 0,
  "updated_at" timestamp(6) DEFAULT CURRENT_TIMESTAMP
)
;
ALTER TABLE "analysis_data"."personal_baseline_metrics" OWNER TO "swimming_coach";

-- ----------------------------
-- Table structure for weekly_summary
-- ----------------------------
DROP TABLE IF EXISTS "analysis_data"."weekly_summary";
CREATE TABLE "analysis_data"."weekly_summary" (
  "week_id" int4 NOT NULL DEFAULT nextval('"analysis_data".weekly_summary_week_id_seq'::regclass),
  "start_date" date NOT NULL,
  "end_date" date NOT NULL,
  "total_sessions" int4 NOT NULL DEFAULT 0,
  "total_distance" int4 NOT NULL DEFAULT 0,
  "total_duration" float4 NOT NULL,
  "avg_pace" float4,
  "avg_heart_rate" float4,
  "training_frequency" int4 NOT NULL DEFAULT 0,
  "main_stroke_distribution" jsonb,
  "total_calories" int4
)
;
ALTER TABLE "analysis_data"."weekly_summary" OWNER TO "swimming_coach";
COMMENT ON COLUMN "analysis_data"."weekly_summary"."week_id" IS '周ID，主键';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."start_date" IS '周开始日期';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."end_date" IS '周结束日期';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."total_sessions" IS '总训练次数';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."total_distance" IS '总距离（米）';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."total_duration" IS '总训练时长, 单位：秒';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."avg_pace" IS '平均每百米配速, 单位：秒';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."avg_heart_rate" IS '平均心率';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."training_frequency" IS '训练频率（每周训练次数）';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."main_stroke_distribution" IS '主要泳姿分布（JSON格式）';
COMMENT ON COLUMN "analysis_data"."weekly_summary"."total_calories" IS '总热量消耗';
COMMENT ON TABLE "analysis_data"."weekly_summary" IS '周度游泳训练汇总统计表';

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "analysis_data"."monthly_summary_month_id_seq"
OWNED BY "analysis_data"."monthly_summary"."month_id";
SELECT setval('"analysis_data"."monthly_summary_month_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "analysis_data"."personal_baseline_metrics_metric_id_seq"
OWNED BY "analysis_data"."personal_baseline_metrics"."metric_id";
SELECT setval('"analysis_data"."personal_baseline_metrics_metric_id_seq"', 1, false);

-- ----------------------------
-- Alter sequences owned by
-- ----------------------------
ALTER SEQUENCE "analysis_data"."weekly_summary_week_id_seq"
OWNED BY "analysis_data"."weekly_summary"."week_id";
SELECT setval('"analysis_data"."weekly_summary_week_id_seq"', 1, false);

-- ----------------------------
-- Uniques structure for table monthly_summary
-- ----------------------------
ALTER TABLE "analysis_data"."monthly_summary" ADD CONSTRAINT "monthly_summary_month_date_key" UNIQUE ("month_date");

-- ----------------------------
-- Checks structure for table monthly_summary
-- ----------------------------
ALTER TABLE "analysis_data"."monthly_summary" ADD CONSTRAINT "valid_month_date" CHECK (EXTRACT(day FROM month_date) = 1::numeric);

-- ----------------------------
-- Primary Key structure for table monthly_summary
-- ----------------------------
ALTER TABLE "analysis_data"."monthly_summary" ADD CONSTRAINT "monthly_summary_pkey" PRIMARY KEY ("month_id");

-- ----------------------------
-- Uniques structure for table personal_baseline_metrics
-- ----------------------------
ALTER TABLE "analysis_data"."personal_baseline_metrics" ADD CONSTRAINT "unique_measure" UNIQUE ("stroke", "distance", "pool_length");

-- ----------------------------
-- Primary Key structure for table personal_baseline_metrics
-- ----------------------------
ALTER TABLE "analysis_data"."personal_baseline_metrics" ADD CONSTRAINT "personal_baseline_metrics_pkey" PRIMARY KEY ("metric_id");

-- ----------------------------
-- Uniques structure for table weekly_summary
-- ----------------------------
ALTER TABLE "analysis_data"."weekly_summary" ADD CONSTRAINT "weekly_summary_start_date_end_date_key" UNIQUE ("start_date", "end_date");

-- ----------------------------
-- Primary Key structure for table weekly_summary
-- ----------------------------
ALTER TABLE "analysis_data"."weekly_summary" ADD CONSTRAINT "weekly_summary_pkey" PRIMARY KEY ("week_id");
