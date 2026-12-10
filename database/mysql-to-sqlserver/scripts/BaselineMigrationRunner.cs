using System;
using System.Collections.Generic;
using System.Data.Common;
using System.Data.OleDb;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using System.Xml;
using Microsoft.SqlServer.Dts.Runtime;

public static class BaselineMigrationRunner
{
    private const string Database = "migration_test";
    private const string Account = "migration_agent";
    private const string MySqlAssembly =
        "MySql.Data, Version=26.7.0.0, Culture=neutral, PublicKeyToken=c5687fc88969c44d";

    private sealed class ReviewedPackage
    {
        public readonly string Sha256;
        public readonly string Table;

        public ReviewedPackage(string sha256, string table)
        {
            Sha256 = sha256;
            Table = table;
        }

        public string Destination { get { return "dbo." + Table; } }
        public string QuotedDestination { get { return "[dbo].[" + Table + "]"; } }
    }

    private static readonly Dictionary<string, ReviewedPackage> PackageAllowlist =
        new Dictionary<string, ReviewedPackage>(StringComparer.Ordinal)
        {
            { "standard_types_baseline_001.dtsx", new ReviewedPackage(
                "BDA8147A895BBB94976969DE4F6072B462C69545F455E269199A79C24CF61A7C",
                "standard_types_baseline_001") },
            { "standard_types_precision_001.dtsx", new ReviewedPackage(
                "BD4BEEE5DF97E2B97CAE716D921BFDEF5FBE7BCCE7F86DD232F13C7782996234",
                "standard_types_precision_001") },
            { "standard_types_utc_001.dtsx", new ReviewedPackage(
                "89EB630C7974010C835BA1373696B0DC1657791115E9CB7EAC89F9C76B00E0E6",
                "standard_types_utc_001") },
            { "standard_types_baseline_002_driver18_publication.dtsx", new ReviewedPackage(
                "E7C735D651CB63D220B4A43A425F7C1C49323EE97CA71C5F4927FED1D12FFD7F",
                "standard_types_baseline_002") },
            { "standard_types_utc_002_publication.dtsx", new ReviewedPackage(
                "03053E44450F5F514C81A80F8C2A6710E47AC354B6C6D3B03E48588555C52A5A",
                "standard_types_utc_002") },
            { "standard_types_session_002_publication.dtsx", new ReviewedPackage(
                "534D6C290717AC5E7365AE796A46ADF631A21ABEC7CE67A67CF0D7EF44A46B4C",
                "standard_types_session_002") },
            { "standard_types_phase1c_001.dtsx", new ReviewedPackage(
                "75F724F3FEDAE66F4E323A3898693F62BC192176CFBCB2FFE699013A40A395BD",
                "standard_types_phase1c_001") }
        };

    [STAThread]
    public static int Main(string[] arguments)
    {
        try
        {
            if (arguments.Length != 4 || (arguments[3] != "Preflight" && arguments[3] != "Execute"))
                return 2;
            ReviewedPackage reviewed;
            if (!PackageAllowlist.TryGetValue(arguments[0], out reviewed))
            {
                Console.WriteLine("FAIL: package selector is not on the reviewed allowlist.");
                return 3;
            }
            string scriptsDirectory = Path.GetDirectoryName(Assembly.GetExecutingAssembly().Location);
            string packagePath = Path.GetFullPath(Path.Combine(scriptsDirectory, "..", arguments[0]));
            return Run(packagePath, reviewed, arguments[1], arguments[2], arguments[3] == "Execute");
        }
        catch (Exception error)
        {
            ReportError("SSIS 160 host", error);
            return 2;
        }
    }

    private static int Run(string packagePath, ReviewedPackage reviewed, string pythonLauncher,
        string helperPath, bool execute)
    {
        try
        {
            // Keep a shared-read lock for the entire operation, including SSIS loading.
            using (var packageFile = File.Open(packagePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                if (Hash(packageFile) != reviewed.Sha256)
                {
                    Console.WriteLine("FAIL: package does not match its reviewed SHA-256.");
                    return 3;
                }
                Console.WriteLine("Reviewed package SHA-256 verified before setup.");
                int result;
                bool unchanged;
                try
                {
                    if (HasExpectedDestination(packageFile, reviewed))
                        result = RunReviewedPackage(packagePath, reviewed, pythonLauncher, helperPath, execute);
                    else
                    {
                        Console.WriteLine("FAIL: package destination differs from the reviewed destination.");
                        result = 3;
                    }
                }
                finally
                {
                    unchanged = Hash(packageFile) == reviewed.Sha256;
                    Console.WriteLine(unchanged
                        ? "Reviewed package SHA-256 verified after operation."
                        : "FAIL: package SHA-256 changed during the operation.");
                }
                return unchanged ? result : 3;
            }
        }
        catch (Exception error)
        {
            ReportError("package integrity", error);
            return 3;
        }
    }

    private static string Hash(Stream stream)
    {
        stream.Position = 0;
        using (SHA256 hash = SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "");
    }

    private static bool HasExpectedDestination(Stream packageFile, ReviewedPackage reviewed)
    {
        packageFile.Position = 0;
        var xml = new XmlDocument { XmlResolver = null };
        var settings = new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null };
        using (XmlReader reader = XmlReader.Create(packageFile, settings))
            xml.Load(reader);

        var namespaces = new XmlNamespaceManager(xml.NameTable);
        namespaces.AddNamespace("sql", "www.microsoft.com/sqlserver/dts/tasks/sqltask");
        XmlNodeList rowsets = xml.SelectNodes("//property[@name='OpenRowset']");
        XmlNodeList statements = xml.SelectNodes("//@sql:SqlStatementSource", namespaces);
        return rowsets.Count == 1 && rowsets[0].InnerText == reviewed.QuotedDestination &&
            statements.Count == 1 && statements[0].Value.StartsWith(
                "CREATE TABLE " + reviewed.QuotedDestination + " (", StringComparison.Ordinal);
    }

    private static int RunReviewedPackage(string path, ReviewedPackage reviewed, string python,
        string helper, bool execute)
    {
        string phase = "SSIS 160 package load";
        int failureCode = 2;
        var events = new SafeEvents();
        Package package = null;
        try
        {
            if (!Environment.Is64BitProcess || !typeof(Package).Assembly.GlobalAssemblyCache ||
                typeof(Package).Assembly.GetName().Version.Major != 16)
                throw new InvalidOperationException();

            var application = new Application();
            package = application.LoadPackage(path, events);
            if (package == null || events.Errors != 0)
                throw new InvalidOperationException();

            phase = "package scope";
            failureCode = 3;
            if (package.ProtectionLevel != DTSProtectionLevel.DontSaveSensitive ||
                package.Connections.Count != 2)
                throw new InvalidOperationException();
            package.LoggingMode = DTSLoggingMode.Disabled;

            ConnectionManager source = package.Connections["SourceConnectionAdoNET"];
            ConnectionManager target = package.Connections["DestinationConnectionOLEDB"];
            phase = "provider initialization";
            failureCode = 2;
            Assembly connector = Assembly.Load(MySqlAssembly);
            var mysqlBuilder = (DbConnectionStringBuilder)Activator.CreateInstance(
                connector.GetType("MySql.Data.MySqlClient.MySqlConnectionStringBuilder", true));
            mysqlBuilder.ConnectionString = source.ConnectionString;
            var sqlBuilder = new OleDbConnectionStringBuilder(target.ConnectionString);

            phase = "connection scope";
            failureCode = 3;
            Require(mysqlBuilder, "Server", "localhost");
            Require(mysqlBuilder, "Database", Database);
            Require(mysqlBuilder, "User ID", Account);
            Require(sqlBuilder, "Data Source", "localhost");
            Require(sqlBuilder, "Initial Catalog", Database);
            Require(sqlBuilder, "User ID", Account);
            Require(sqlBuilder, "Provider", "MSOLEDBSQL.1");

            phase = "credential pipe";
            failureCode = 4;
            Dictionary<string, string> credentials = ReadCredentials(python, helper);
            mysqlBuilder["Password"] = credentials["mysql"];
            mysqlBuilder["Pooling"] = false;
            sqlBuilder["Password"] = credentials["sqlserver"];
            sqlBuilder["Persist Security Info"] = false;
            sqlBuilder["OLE DB Services"] = -2; // Disable OLE DB resource pooling.
            credentials.Clear();
            source.ConnectionString = mysqlBuilder.ConnectionString;
            // SSIS stores sensitive properties separately and may redact the
            // ConnectionString getter. Keep the builder result for the probe.
            string sqlConnectionString = sqlBuilder.ConnectionString;
            target.ConnectionString = sqlConnectionString;
            mysqlBuilder.Clear();
            sqlBuilder.Clear();

            phase = "MySQL SSIS connection manager";
            failureCode = 5;
            object mysqlConnection = source.AcquireConnection(null);
            try
            {
                var mysql = mysqlConnection as DbConnection;
                if (mysql == null)
                    throw new InvalidOperationException();
                AssertIdentity(mysql, "SELECT DATABASE(), CURRENT_USER()", Account + "@localhost");
            }
            finally
            {
                if (mysqlConnection != null)
                    source.ReleaseConnection(mysqlConnection);
            }
            Console.WriteLine("MySQL SSIS connection manager authenticated to migration_test.");

            phase = "SQL Server SSIS connection manager";
            var storedTarget = new OleDbConnectionStringBuilder(target.ConnectionString);
            Require(storedTarget, "Persist Security Info", "False");
            storedTarget.Clear();
            // The OLE DB manager returns an unmanaged connection. Use its
            // injected settings for a separate, read-only identity and target probe.
            using (var sqlServer = new OleDbConnection(sqlConnectionString))
            {
                sqlConnectionString = null;
                object nativeConnection = target.AcquireConnection(null);
                if (nativeConnection == null)
                    throw new InvalidOperationException();
                target.ReleaseConnection(nativeConnection);
                Console.WriteLine("SQL Server SSIS connection manager authenticated.");

                phase = "SQL Server destination probe";
                sqlServer.Open();
                AssertIdentity(sqlServer, "SELECT DB_NAME(), ORIGINAL_LOGIN()", Account);
                if (TargetExists(sqlServer, reviewed))
                {
                    Console.WriteLine("FAIL: destination " + Database + "." + reviewed.Destination + " already exists.");
                    return 6;
                }
            }
            Console.WriteLine("Verified destination absent: " + Database + "." + reviewed.Destination + ".");
            Console.WriteLine("SSIS 160 load, in-memory injection, and both provider logins verified.");
            if (!execute)
            {
                Console.WriteLine("Preflight passed. SSIS execution was not invoked.");
                return 0;
            }

            phase = "SSIS execution";
            failureCode = 7;
            DTSExecResult result = package.Execute(null, null, events, null, null);
            Console.WriteLine("SSIS result: " + result + ". Error events: " + events.Errors + ".");
            return result == DTSExecResult.Success && events.Errors == 0 ? 0 : 7;
        }
        catch (Exception error)
        {
            ReportError(phase, error);
            if (events.Errors != 0)
                Console.WriteLine("SSIS error events: " + events.Errors + ".");
            return failureCode;
        }
        finally
        {
            if (package != null)
                package.Dispose();
        }
    }

    private static void Require(DbConnectionStringBuilder builder, string keyword, string expected)
    {
        object value;
        if (!builder.TryGetValue(keyword, out value) ||
            !String.Equals(Convert.ToString(value, CultureInfo.InvariantCulture),
                           expected, StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException();
    }

    private static Dictionary<string, string> ReadCredentials(string python, string helper)
    {
        // Ignore Python environment overrides while retaining the user site
        // where the existing connection module's dependencies may be installed.
        var startInfo = new ProcessStartInfo(python, "-3 -B -E \"" + helper + "\"")
        {
            UseShellExecute = false,
            CreateNoWindow = true,
            RedirectStandardOutput = true,
            RedirectStandardError = true
        };
        using (Process process = Process.Start(startInfo))
        {
            var payload = process.StandardOutput.ReadToEndAsync();
            var discardedErrors = process.StandardError.ReadToEndAsync();
            if (!process.WaitForExit(15000))
            {
                process.Kill();
                throw new TimeoutException();
            }
            if (process.ExitCode != 0)
            {
                Console.WriteLine("Credential helper exit code: " + process.ExitCode + ".");
                throw new InvalidOperationException();
            }
            if (!payload.Wait(2000) || !discardedErrors.Wait(2000))
                throw new InvalidOperationException();

            var credentials = new JavaScriptSerializer { MaxJsonLength = 8192 }
                .Deserialize<Dictionary<string, string>>(payload.Result);
            if (credentials == null || credentials.Count != 2 ||
                !credentials.ContainsKey("mysql") || String.IsNullOrEmpty(credentials["mysql"]) ||
                !credentials.ContainsKey("sqlserver") || String.IsNullOrEmpty(credentials["sqlserver"]))
                throw new InvalidOperationException();
            return credentials;
        }
    }

    private static void AssertIdentity(DbConnection connection, string statement, string expectedAccount)
    {
        using (DbCommand command = connection.CreateCommand())
        {
            command.CommandText = statement;
            using (DbDataReader reader = command.ExecuteReader())
            {
                if (!reader.Read() || reader.GetString(0) != Database || reader.GetString(1) != expectedAccount)
                    throw new InvalidOperationException();
            }
        }
    }

    private static bool TargetExists(OleDbConnection connection, ReviewedPackage reviewed)
    {
        using (OleDbCommand command = connection.CreateCommand())
        {
            command.CommandText = "SELECT OBJECT_ID(?)";
            command.Parameters.Add("destination", OleDbType.VarWChar, 128).Value = reviewed.Destination;
            if (command.ExecuteScalar() != DBNull.Value)
                return true;

            command.Parameters.Clear();
            command.CommandText = "SELECT TOP (0) * FROM " + reviewed.QuotedDestination;
            try
            {
                using (OleDbDataReader reader = command.ExecuteReader())
                    return true;
            }
            catch (OleDbException error)
            {
                foreach (OleDbError item in error.Errors)
                    if (item.NativeError == 208 && item.SQLState == "42S02")
                        return false;
                throw;
            }
        }
    }

    private static void ReportError(string phase, Exception error)
    {
        Exception cause = error.GetBaseException();
        Console.WriteLine("FAIL [{0}] {1} (HRESULT 0x{2:X8}).",
            phase, cause.GetType().Name, cause.HResult);
        var sqlError = cause as OleDbException;
        if (sqlError == null)
            return;
        foreach (OleDbError item in sqlError.Errors)
        {
            if (item.SQLState != null &&
                System.Text.RegularExpressions.Regex.IsMatch(item.SQLState, @"\A[A-Z0-9]{5}\z"))
                Console.WriteLine("OLE DB SQLSTATE {0}, native error {1}.", item.SQLState, item.NativeError);
        }
    }

    private sealed class SafeEvents : DefaultEvents
    {
        public int Errors { get; private set; }

        public override bool OnError(DtsObject source, int errorCode, string subComponent,
            string description, string helpFile, int helpContext, string interfaceWithError)
        {
            ++Errors;
            Console.WriteLine("SSIS error code 0x{0:X8}.", errorCode);
            return false;
        }
    }

}
