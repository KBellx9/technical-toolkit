using System;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Xml;
using System.Xml.Linq;
using Microsoft.SqlServer.Dts.Pipeline.Wrapper;
using Microsoft.SqlServer.Dts.Runtime;
using Microsoft.SqlServer.Dts.Tasks.ExecuteSQLTask;

internal static class GenerateStandardTypesPackage
{
    private const string TemplateName = "standard_types_utc_002_publication.dtsx";
    private const string TemplateHash = "03053E44450F5F514C81A80F8C2A6710E47AC354B6C6D3B03E48588555C52A5A";
    private const string PackageName = "standard_types_phase1c_001";
    private const string PackageFileName = PackageName + ".dtsx";
    private const string TemplateRowset = "[dbo].[standard_types_utc_002]";
    private const string TargetRowset = "[dbo].[" + PackageName + "]";
    private const string PreparationTask = "Preparation SQL Task 1";
    private const string DataFlowTask = "Data Flow Task 1";
    private const string DestinationComponent = "Destination - standard_types_utc_002";
    private static readonly XNamespace Dts = "www.microsoft.com/SqlServer/Dts";
    private static readonly XNamespace SqlTask = "www.microsoft.com/sqlserver/dts/tasks/sqltask";

    [STAThread]
    public static int Main(string[] arguments)
    {
        string phase = "offline setup";
        string stagedPath = null;
        try
        {
            Require(arguments.Length == 2 && (arguments[1] == "Generate" || arguments[1] == "Verify"));
            bool verifyOnly = arguments[1] == "Verify";
            string project = Path.GetFullPath(arguments[0]);
            string templatePath = Path.Combine(project, TemplateName);
            string packagePath = Path.Combine(project, PackageFileName);
            if (!verifyOnly && File.Exists(packagePath))
            {
                Console.WriteLine("FAIL: the fixed output already exists. Use -VerifyOnly to check it.");
                return 1;
            }

            using (var template = File.Open(templatePath, FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                phase = "template SHA-256";
                if (Hash(template) != TemplateHash)
                    throw new InvalidDataException();

                phase = "template XML";
                XDocument expected = ReadXml(template);
                var application = new Application();
                if (!verifyOnly)
                {
                    stagedPath = Path.Combine(project, PackageName + "-" + Guid.NewGuid().ToString("N") + ".dtsx");
                    phase = "offline authoring and save";
                    AuthorPackage(application, templatePath, stagedPath);
                }

                string candidatePath = stagedPath ?? packagePath;
                string candidateHash;
                string candidateId;
                using (var candidate = File.Open(candidatePath, FileMode.Open, FileAccess.Read, FileShare.Read))
                {
                    phase = "package semantic diff";
                    XDocument actual = ReadXml(candidate);
                    candidateId = VerifyXml(expected, actual);
                    phase = "SSIS 160 offline reload";
                    VerifyReload(application, candidatePath, actual, candidateId);
                    candidateHash = Hash(candidate);
                }

                if (!verifyOnly)
                {
                    phase = "publish reviewed artifact";
                    File.Move(stagedPath, packagePath);
                }

                Console.WriteLine("Verified semantic diff and SSIS 160 offline reload.");
                Console.WriteLine("Package: {0}", PackageFileName);
                Console.WriteLine("Package ID: {0}", candidateId);
                Console.WriteLine("SHA-256: {0}", candidateHash);
                Console.WriteLine("Destination: migration_test.dbo.{0}", PackageName);
            }

            return 0;
        }
        catch (Exception error)
        {
            Console.WriteLine("FAIL [{0}] {1} (HRESULT 0x{2:X8}).",
                phase, error.GetType().Name, error.HResult);
            return 1;
        }
        finally
        {
            if (stagedPath != null && File.Exists(stagedPath))
                File.Delete(stagedPath);
        }
    }

    private static void AuthorPackage(Application application, string templatePath, string stagedPath)
    {
        var events = new SafeEvents();
        using (Package package = application.LoadPackage(templatePath, events))
        {
            events.RequireSuccess();
            var rowset = OpenRowset(package);
            Require((string)rowset.Value == TemplateRowset);
            var preparation = GetPreparation(package);
            preparation.SqlStatementSource = RetargetDdl(preparation.SqlStatementSource);
            rowset.Value = TargetRowset;
            package.Name = PackageName;
            package.RegenerateID();
            package.ProtectionLevel = DTSProtectionLevel.DontSaveSensitive;
            package.CreatorName = "";
            package.CreatorComputerName = "";
            application.SaveToXml(stagedPath, package, events);
            events.RequireSuccess();
        }
    }

    private static string VerifyXml(XDocument expected, XDocument actual)
    {
        XElement expectedPackage = expected.Root;
        XElement actualPackage = actual.Root;
        expectedPackage.SetAttributeValue(Dts + "ObjectName", PackageName);
        string candidateId = ExpectNewGuid(expectedPackage, actualPackage, Dts + "DTSID");
        ExpectNewGuid(expectedPackage, actualPackage, Dts + "VersionGUID");

        XName versionStamp = Dts + "LastModifiedProductVersion";
        string versionText = (string)actualPackage.Attribute(versionStamp);
        Version productVersion;
        Require(Version.TryParse(versionText, out productVersion) && productVersion.Major == 16);
        expectedPackage.SetAttributeValue(versionStamp, versionText);

        // ManagedDTS 160 omits the two empty sensitive placeholders from UTC 002.
        XElement[] placeholders = expectedPackage.Element(Dts + "ConnectionManagers")
            .Descendants(Dts + "Password").ToArray();
        Require(placeholders.Length == 2 && placeholders.All(element => element.Value.Length == 0));
        foreach (XElement placeholder in placeholders)
            placeholder.Remove();

        XAttribute statement = PreparationStatement(expected);
        statement.Value = RetargetDdl(statement.Value);
        expected.Descendants("property").Single(element => (string)element.Attribute("name") == "OpenRowset")
            .Value = TargetRowset;

        // Match the entire pinned package after accounting for reviewed changes.
        // This preserves every column, reference and property, including connection strings.
        NormalizeAttributes(expected);
        NormalizeAttributes(actual);
        Require(XNode.DeepEquals(expected, actual));
        return candidateId;
    }

    private static void VerifyReload(Application application, string path, XDocument actual, string candidateId)
    {
        var events = new SafeEvents();
        using (Package package = application.LoadPackage(path, events))
        {
            events.RequireSuccess();
            Require(package.ProtectionLevel == DTSProtectionLevel.DontSaveSensitive &&
                package.Name == PackageName && Guid.Parse(package.ID) == Guid.Parse(candidateId) &&
                package.Connections.Count == 2 && package.Executables.Count == 2 &&
                package.PrecedenceConstraints.Count == 1 && (string)OpenRowset(package).Value == TargetRowset &&
                GetPreparation(package).SqlStatementSource == PreparationStatement(actual).Value);

            foreach (XElement manager in actual.Root.Element(Dts + "ConnectionManagers").Elements())
            {
                string name = (string)manager.Attribute(Dts + "ObjectName");
                Require(Guid.Parse(package.Connections[name].ID) == Guid.Parse((string)manager.Attribute(Dts + "DTSID")));
            }
        }
    }

    private static XAttribute PreparationStatement(XDocument document)
    {
        return document.Descendants(SqlTask + "SqlTaskData").Single().Attribute(SqlTask + "SqlStatementSource");
    }

    private static ExecuteSQLTask GetPreparation(Package package)
    {
        return (ExecuteSQLTask)((TaskHost)package.Executables[PreparationTask]).InnerObject;
    }

    private static IDTSCustomProperty100 OpenRowset(Package package)
    {
        var pipeline = (MainPipe)((TaskHost)package.Executables[DataFlowTask]).InnerObject;
        return pipeline.ComponentMetaDataCollection[DestinationComponent].CustomPropertyCollection["OpenRowset"];
    }

    private static string RetargetDdl(string ddl)
    {
        string prefix = "CREATE TABLE " + TemplateRowset;
        Require(ddl.StartsWith(prefix + " (", StringComparison.Ordinal));
        return "CREATE TABLE " + TargetRowset + ddl.Substring(prefix.Length);
    }

    private static string ExpectNewGuid(XElement expected, XElement actual, XName name)
    {
        string value = (string)actual.Attribute(name);
        Guid id;
        Require(Guid.TryParseExact(value, "B", out id) && id != Guid.Empty &&
            id != Guid.Parse((string)expected.Attribute(name)));
        expected.SetAttributeValue(name, value);
        return value;
    }

    private static XDocument ReadXml(Stream stream)
    {
        stream.Position = 0;
        var settings = new XmlReaderSettings
        {
            DtdProcessing = DtdProcessing.Prohibit,
            XmlResolver = null,
            IgnoreWhitespace = true
        };
        using (XmlReader reader = XmlReader.Create(stream, settings))
            return XDocument.Load(reader);
    }

    private static void NormalizeAttributes(XDocument document)
    {
        foreach (XElement element in document.Descendants())
        {
            element.ReplaceAttributes(element.Attributes()
                .Where(attribute => !attribute.IsNamespaceDeclaration)
                .OrderBy(attribute => attribute.Name.ToString(), StringComparer.Ordinal).ToArray());
        }
    }

    private static string Hash(Stream stream)
    {
        stream.Position = 0;
        using (SHA256 hash = SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-", "");
    }

    private static void Require(bool condition)
    {
        if (!condition)
            throw new InvalidDataException();
    }

    private sealed class SafeEvents : DefaultEvents
    {
        private bool hasErrors;

        public override bool OnError(DtsObject source, int errorCode, string subComponent,
            string description, string helpFile, int helpContext, string idOfInterfaceWithError)
        {
            hasErrors = true;
            Console.WriteLine("SSIS load/save error 0x{0:X8}.", errorCode);
            return false;
        }

        public void RequireSuccess()
        {
            Require(!hasErrors);
        }
    }
}
